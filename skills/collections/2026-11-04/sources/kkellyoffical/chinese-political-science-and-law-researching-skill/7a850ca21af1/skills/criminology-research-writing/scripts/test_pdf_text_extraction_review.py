#!/usr/bin/env python3
"""可选 PDF 提取器的合成测试；不读取研究语料或本机诊断目录。"""

import copy
import argparse
import dataclasses
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pdf_native_text_worker as worker
import pdf_text_extraction_review as review


def valid():
    payload = {
        "schemaVersion": review.SCHEMA, "status": "complete",
        "profile": review.PROFILE, "engineVersion": "1.28.2",
        "sourceSha256": "a" * 64, "reviewedBy": "synthetic-reviewer",
        "reviewedAt": "2026-01-01T00:00:00+00:00",
        "reason": "合成测试声明，不代表真实文献阅读。",
        "allPagesVisuallyCompared": True,
    }
    payload["reviewSha256"] = review.review_hash(payload)
    return payload


def declaration_tests():
    payload = valid()
    parsed = review.parse_review(payload)
    assert review.binding_error(parsed, source_sha256="a" * 64) is None
    assert review.binding_error(parsed, source_sha256="b" * 64)
    assert review.binding_error(parsed, source_sha256="a" * 64, expected_engine_version="0.0.0")
    assert review.binding_error(dataclasses.replace(parsed, all_pages_visually_compared=False), source_sha256="a" * 64)
    invalids = [
        {"unexpected": True}, {"allPagesVisuallyCompared": False},
        {"allPagesVisuallyCompared": 1}, {"reviewedBy": "  "},
        {"reason": "\n"}, {"reason": "长" * 1001},
        {"engineVersion": "latest"}, {"profile": "poppler"},
        {"sourceSha256": "wrong"}, {"reviewedAt": "2026-01-01"},
    ]
    for changes in invalids:
        bad = {**payload, **changes}
        bad["reviewSha256"] = review.review_hash(bad)
        try:
            review.parse_review(bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"无效声明被接收：{list(changes)}")
    stale = copy.deepcopy(payload)
    stale["reason"] = "已修改但未重算绑定"
    try:
        review.parse_review(stale)
    except ValueError:
        pass
    else:
        raise AssertionError("哈希漂移未拒绝")


class FakeDocument:
    def __init__(self, texts):
        self.texts = texts
        self.closed = False

    def __len__(self):
        return len(self.texts)

    def __iter__(self):
        for text in self.texts:
            yield SimpleNamespace(get_text=lambda *args, text=text, **kwargs: text)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.closed = True


def worker_contract_tests():
    def run(*extra, version="1.28.2", missing=False, unreadable=False):
        document = FakeDocument(["合成第一页", "合成第二页"])
        def open_document(*args):
            if unreadable:
                raise ValueError("synthetic unreadable input")
            return document
        sdk = SimpleNamespace(VersionBind=version, open=open_document)
        sink = io.BytesIO()
        argv = ["worker", "--input", "synthetic-input.pdf", "--expected-engine-version", "1.28.2", "--max-bytes", "1000", *extra]
        with patch.object(sys, "argv", argv), patch.object(sys, "stdout", SimpleNamespace(buffer=sink)), patch.object(worker.importlib, "import_module", side_effect=ImportError() if missing else None, return_value=sdk):
            code = worker.main()
        return code, sink.getvalue(), document.closed
    code, raw, closed = run()
    assert code == 0 and closed and raw.decode() == "合成第一页\f合成第二页"
    assert run(missing=True)[0] == 10
    assert run(version="0.0.0")[0] == 11
    assert run(unreadable=True)[0] == 12
    assert run("--max-bytes", "1")[0:3:2] == (13, True)
    assert run("--max-pages", "1")[0:3:2] == (14, True)
    assert run("--timeout-seconds", "0")[0:3:2] == (15, True)


def synthetic_pdf():
    """生成两页原创 ASCII 文本 PDF，不需要其他第三方依赖。"""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 300] /Resources << /Font << /F1 5 0 R >> >> /Contents 6 0 R >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 300] /Resources << /Font << /F1 5 0 R >> >> /Contents 7 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for word in (b"Synthetic first page", b"Synthetic second page"):
        stream = b"BT /F1 12 Tf 20 200 Td (" + word + b") Tj ET\n"
        objects.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"endstream")
    raw = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, value in enumerate(objects, 1):
        offsets.append(len(raw))
        raw.extend(str(index).encode() + b" 0 obj\n" + value + b"\nendobj\n")
    xref = len(raw)
    raw.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        raw.extend(f"{offset:010d} 00000 n \n".encode())
    raw.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(raw)


def isolated_worker_tests():
    # 正式 worker 使用 -I；用户 site-packages/PYTHONPATH 可见不代表隔离子进程可用。
    probe = subprocess.run(
        [sys.executable, "-I", "-c", "import pymupdf; print(pymupdf.VersionBind)"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False, timeout=10,
    )
    if probe.returncode:
        if os.environ.get("REQUIRE_PYMUPDF_TESTS") == "1":
            raise AssertionError("本测试任务要求隔离 Python 进程能够导入 PyMuPDF")
        print("PyMuPDF 实际子进程测试：跳过（隔离 Python 进程无法导入可选依赖）；合成 worker 分支测试已执行。")
        return
    engine_version = probe.stdout.decode("ascii").strip()
    with tempfile.TemporaryDirectory(prefix="cpsl-native-pdf-test-") as temporary:
        source = Path(temporary) / "synthetic.pdf"
        source.write_bytes(synthetic_pdf())
        base = [sys.executable, "-I", str(Path(worker.__file__).resolve()), "--input", str(source), "--expected-engine-version", engine_version, "--max-bytes", "100000"]
        def run(*extra):
            return subprocess.run([*base, *extra], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False, timeout=10)
        result = run()
        assert result.returncode == 0, result.returncode
        pages = result.stdout.decode("utf-8").split("\f")
        assert len(pages) == 2 and "Synthetic first page" in pages[0] and "Synthetic second page" in pages[1]
        assert run("--expected-engine-version", "0.0.0").returncode == 11
        assert run("--max-bytes", "1").returncode == 13
        assert run("--max-pages", "1").returncode == 14
        assert run("--timeout-seconds", "0").returncode == 15


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    declaration_tests()
    worker_contract_tests()
    isolated_worker_tests()
    print("pdf-text-extraction-review synthetic tests: PASS")
