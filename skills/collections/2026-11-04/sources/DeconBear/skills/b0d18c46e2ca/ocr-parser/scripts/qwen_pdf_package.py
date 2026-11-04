#!/usr/bin/env python3
"""OCR a PDF with qwen3.5-ocr and write a QM/reference-style package.

Package layout (same idea as math_ai/QM/reference/<name>/):

    <out_dir>/
      <name>.pdf
      <name>.md
      images/           # downloaded figure assets; md refs use images/...
      _pages/           # per-chunk markdown (≤50 pages each)
      _ocr_raw/         # optional raw intermediate text
      _ocr_meta.json

Usage:
  python qwen_pdf_package.py paper.pdf
  python qwen_pdf_package.py paper.pdf --out-dir ./ref/paper
"""
from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

PAGE_LIMIT = 50
MODEL = "qwen3.5-ocr"
BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
IMG_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")


def load_dotenv() -> None:
    skill_dir = Path(__file__).resolve().parent.parent
    path = skill_dir / ".env"
    if not path.is_file():
        return
    try:
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key, val = key.strip(), val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
    except OSError:
        pass


def api_key() -> str:
    key = os.environ.get("DASHSCOPE_API_KEY", "").strip()
    if key:
        return key
    sys.exit("error: DASHSCOPE_API_KEY is not set (see .env.example)")


def require_fitz():
    try:
        import fitz  # noqa: F401
    except ImportError:
        sys.exit("error: PyMuPDF required for PDF split — pip install pymupdf")


MAX_CHUNK_BYTES = 8_000_000  # keep base64 JSON payload under API string limit (~28M chars)


def _save_pdf_chunk(doc, from_page: int, to_page: int, path: Path,
                    max_bytes: int = MAX_CHUNK_BYTES) -> None:
    """Save pages; if still too large, rasterize to JPEG pages."""
    import fitz

    chunk = fitz.open()
    chunk.insert_pdf(doc, from_page=from_page, to_page=to_page)
    chunk.save(path, garbage=4, deflate=True, clean=True)
    chunk.close()
    if path.stat().st_size <= max_bytes:
        return

    # Fallback: render pages to JPEG and rebuild a compact PDF.
    print(f"[split] compress {path.name} ({path.stat().st_size} bytes → JPEG pages)")
    out = fitz.open()
    for i in range(from_page, to_page + 1):
        page = doc[i]
        # Start moderate; step down if needed.
        for dpi, quality in ((120, 70), (100, 60), (72, 50)):
            pix = page.get_pixmap(dpi=dpi, alpha=False)
            jpg = pix.tobytes("jpeg", jpg_quality=quality)
            img_doc = fitz.open("jpeg", jpg)
            rect = img_doc[0].rect
            new_page = out.new_page(width=rect.width, height=rect.height)
            new_page.insert_image(new_page.rect, stream=jpg)
            img_doc.close()
            # probe cumulative size roughly by temp save every page end
            break
    out.save(path, garbage=4, deflate=True)
    out.close()
    if path.stat().st_size > max_bytes and from_page != to_page:
        # Caller should use smaller page groups; leave as-is for 1-page case.
        print(f"[split] warn still large: {path.name} {path.stat().st_size} bytes")


def split_pdf(src: Path, out_dir: Path, pages_per_chunk: int = PAGE_LIMIT) -> list[Path]:
    import fitz

    out_dir.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(src)
    paths: list[Path] = []
    part = 0
    start = 0
    while start < doc.page_count:
        end = min(start + pages_per_chunk, doc.page_count) - 1
        part += 1
        path = out_dir / f"part_{part:02d}_p{start + 1:03d}-{end + 1:03d}.pdf"
        _save_pdf_chunk(doc, start, end, path)
        # If multi-page chunk remains oversized, fall back to single pages.
        if path.stat().st_size > MAX_CHUNK_BYTES and start != end:
            path.unlink(missing_ok=True)
            part -= 1
            for pno in range(start, end + 1):
                part += 1
                one = out_dir / f"part_{part:02d}_p{pno + 1:03d}-{pno + 1:03d}.pdf"
                _save_pdf_chunk(doc, pno, pno, one)
                paths.append(one)
                print(f"[split] {one.name} pages {pno + 1}-{pno + 1} "
                      f"size={one.stat().st_size}")
        else:
            paths.append(path)
            print(f"[split] {path.name} pages {start + 1}-{end + 1} "
                  f"size={path.stat().st_size}")
        start = end + 1
    doc.close()
    return paths


def layouts_to_markdown(obj: dict) -> str:
    layouts = sorted(
        obj.get("layouts") or [],
        key=lambda x: (x.get("pageNum") or 0, x.get("index") or 0),
    )
    parts: list[str] = []
    for item in layouts:
        md = (item.get("markdownContent") or item.get("text") or "").strip()
        if md and md != "[empty]":
            parts.append(md)
    text = "\n\n".join(parts)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def extract_ocr_text(data: dict) -> str:
    def walk(obj, want: str):
        if isinstance(obj, dict):
            if want in obj and obj[want]:
                return obj[want]
            for v in obj.values():
                got = walk(v, want)
                if got:
                    return got
        elif isinstance(obj, list):
            for v in obj:
                got = walk(v, want)
                if got:
                    return got
        return None

    text = walk(data, "text")
    if isinstance(text, str) and text.strip() and not text.strip().startswith("{"):
        return text.strip() + "\n"

    ocr = walk(data, "ocr_result")
    if isinstance(ocr, dict) and "layouts" in ocr:
        return layouts_to_markdown(ocr)
    if isinstance(ocr, str):
        try:
            parsed = json.loads(ocr)
            if isinstance(parsed, dict) and "layouts" in parsed:
                return layouts_to_markdown(parsed)
        except Exception:
            pass
        return ocr
    if isinstance(text, str) and text.strip():
        return text.strip() + "\n"
    return json.dumps(data, ensure_ascii=False, indent=2)


def responses_pdf_ocr(pdf_path: Path, model: str = MODEL, key: str | None = None,
                      base: str = BASE_URL, retries: int = 3) -> str:
    key = key or api_key()
    b64 = base64.b64encode(pdf_path.read_bytes()).decode("ascii")
    body = {
        "model": model,
        "input": [{
            "role": "user",
            "content": [{
                "type": "input_file",
                "file_url": f"data:application/pdf;base64,{b64}",
            }],
        }],
        "ocr_options": {"task": "document_parsing"},
    }
    url = f"{base.rstrip('/')}/responses"
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            print(f"[ocr] {pdf_path.name} attempt {attempt}/{retries} "
                  f"bytes={pdf_path.stat().st_size}")
            req = urllib.request.Request(
                url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST",
            )
            with urllib.request.urlopen(req, timeout=600) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            text = extract_ocr_text(data)
            if not text.strip():
                raise RuntimeError("empty OCR result")
            return text
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")[:500]
            last_err = RuntimeError(f"HTTP {e.code}: {detail}")
            print(f"[ocr] fail: HTTP {e.code}: {detail}")
            if attempt < retries:
                time.sleep(min(30, 5 * attempt))
        except Exception as e:
            last_err = e
            print(f"[ocr] fail: {type(e).__name__}: {e}")
            if attempt < retries:
                time.sleep(min(30, 5 * attempt))
    raise RuntimeError(f"OCR failed for {pdf_path}: {last_err}")


def guess_ext(url: str, alt: str, content_type: str | None) -> str:
    for candidate in (alt, url.split("?")[0]):
        m = re.search(r"\.(jpe?g|png|gif|webp)$", candidate, re.I)
        if m:
            ext = m.group(1).lower()
            return "jpg" if ext == "jpeg" else ext
    if content_type:
        ct = content_type.split(";")[0].strip().lower()
        return {
            "image/jpeg": "jpg", "image/png": "png",
            "image/gif": "gif", "image/webp": "webp",
        }.get(ct, "png")
    return "png"


def download_images(markdown: str, images_dir: Path) -> str:
    matches = list(IMG_RE.finditer(markdown))
    if not matches:
        return markdown
    images_dir.mkdir(parents=True, exist_ok=True)
    url_to_rel: dict[str, str] = {}
    used: set[str] = set()
    for i, m in enumerate(matches, 1):
        alt, url = m.group(1), m.group(2)
        if url in url_to_rel or not url.startswith(("http://", "https://")):
            continue
        stem = re.sub(r"[^\w\-]+", "_", Path(alt).stem if alt else f"img_{i:03d}").strip("_")[:80]
        if not stem:
            stem = f"img_{i:03d}"
        ext = guess_ext(url, alt, None)
        name = f"{stem}.{ext}"
        n = 2
        while name.lower() in used:
            name = f"{stem}_{n}.{ext}"
            n += 1
        dest = images_dir / name
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "ocr-parser/1.0", "Accept": "image/*,*/*"},
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = resp.read()
                ctype = resp.headers.get("Content-Type")
            preferred = guess_ext(url, alt, ctype)
            if dest.suffix.lstrip(".").lower() != preferred:
                dest = dest.with_suffix("." + preferred)
                name = dest.name
            dest.write_bytes(data)
            used.add(name.lower())
            url_to_rel[url] = f"images/{name}"
            print(f"[img] {name} ({len(data)} bytes)")
        except Exception as e:
            print(f"[img] FAIL {url[:80]}… {e}")
            url_to_rel[url] = url

    def repl(m: re.Match[str]) -> str:
        alt, url = m.group(1), m.group(2)
        local = url_to_rel.get(url, url)
        new_alt = Path(local).name if local != url else (alt or Path(local).name)
        return f"![{new_alt}]({local})"

    return IMG_RE.sub(repl, markdown)


def choose_pages_per_chunk(src: Path, page_count: int, requested: int = PAGE_LIMIT,
                           target_bytes: int = 2_500_000) -> int:
    """Keep each request small enough for base64 PDF upload (~few MB)."""
    if page_count <= 0:
        return 1
    approx = max(1, src.stat().st_size // page_count)
    by_size = max(1, target_bytes // approx)
    chosen = max(1, min(requested, by_size, page_count))
    print(f"[split] auto pages_per_chunk={chosen} "
          f"(~{approx / 1e6:.2f} MB/page, file={src.stat().st_size / 1e6:.1f} MB)")
    return chosen


def package_pdf(src: Path, out_dir: Path, model: str = MODEL,
                pages_per_chunk: int = PAGE_LIMIT) -> Path:
    require_fitz()
    import fitz

    src = src.resolve()
    name = src.stem
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    images_dir = out_dir / "images"
    pages_dir = out_dir / "_pages"
    raw_dir = out_dir / "_ocr_raw"
    work_parts = out_dir / "_work_parts"
    for d in (images_dir, pages_dir, raw_dir):
        d.mkdir(parents=True, exist_ok=True)

    dst_pdf = out_dir / f"{name}.pdf"
    if src.resolve() != dst_pdf.resolve():
        shutil.copy2(src, dst_pdf)

    doc = fitz.open(src)
    page_count = doc.page_count
    doc.close()

    pages_per_chunk = choose_pages_per_chunk(src, page_count, requested=pages_per_chunk)
    # Fresh work dir so old oversized parts are not reused.
    if work_parts.exists():
        shutil.rmtree(work_parts, ignore_errors=True)
    part_pdfs = split_pdf(src, work_parts, pages_per_chunk=pages_per_chunk)
    part_mds: list[Path] = []
    for pdf in part_pdfs:
        page_md = pages_dir / f"{pdf.stem}.md"
        raw_md = raw_dir / f"{pdf.stem}.md"
        if page_md.is_file() and page_md.stat().st_size > 50:
            print(f"[ocr] skip existing {page_md.name}")
            part_mds.append(page_md)
            continue
        text = responses_pdf_ocr(pdf, model=model)
        raw_md.write_text(text, encoding="utf-8")
        # If model returned layout JSON, convert; extract_ocr_text already prefers md.
        page_md.write_text(text, encoding="utf-8")
        part_mds.append(page_md)
        print(f"[ocr] saved {page_md.name} chars={len(text)}")

    chunks = []
    for i, p in enumerate(part_mds, 1):
        chunks.append(f"<!-- OCR part {i}: {p.stem} -->\n\n{p.read_text(encoding='utf-8').strip()}\n")
    merged = (
        f"# {name}\n\n"
        f"> OCR via `{model}` (`document_parsing`), "
        f"{len(part_mds)} chunk(s), ≤{pages_per_chunk} pages each.\n\n"
        + "\n---\n\n".join(chunks)
    )
    merged = download_images(merged, images_dir)
    out_md = out_dir / f"{name}.md"
    out_md.write_text(merged, encoding="utf-8")

    meta = {
        "source_pdf": f"{name}.pdf",
        "model": model,
        "task": "document_parsing",
        "pages": page_count,
        "chunks": len(part_mds),
        "pages_per_chunk": pages_per_chunk,
        "embedded_images": len(list(images_dir.glob("*.*"))),
        "page_renders": 0,
        "md_chars": len(merged),
        "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    (out_dir / "_ocr_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8",
    )

    # drop temporary split PDFs
    shutil.rmtree(work_parts, ignore_errors=True)
    print(f"[done] {out_dir}")
    return out_dir


def main() -> int:
    load_dotenv()
    p = argparse.ArgumentParser(description="qwen3.5-ocr PDF → QM/reference-style package")
    p.add_argument("pdf", type=Path)
    p.add_argument("--out-dir", type=Path, default=None,
                   help="Package directory (default: <pdf_parent>/<stem>/)")
    p.add_argument("--model", default=MODEL)
    p.add_argument("--pages-per-chunk", type=int, default=PAGE_LIMIT)
    args = p.parse_args()
    src = args.pdf.resolve()
    if not src.is_file():
        sys.exit(f"error: PDF not found: {src}")
    out_dir = args.out_dir or (src.parent / src.stem)
    package_pdf(src, out_dir, model=args.model, pages_per_chunk=args.pages_per_chunk)
    return 0


if __name__ == "__main__":
    sys.exit(main())
