# -*- coding: utf-8 -*-
"""
AI文档审查官 —— 一条命令给 PPT/Word/PDF 做全面体检
链路: (pptx 自动转 docx) → 上传 Dify「课件审查助手」→ qwen3.8-max 四段式审查 → Markdown 报告

用法:
  python review.py <文件.pptx|.docx|.pdf|.md|.txt> [--grade 8-12岁] [--out 报告路径.md]

限制: 文件 ≤ 15MB；.ppt（老格式）请先另存为 .pptx
依赖: 仅 .pptx 需要 python-pptx + python-docx（pip install python-pptx python-docx）

制作人: 张维
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = "https://ai.shengtongedu.cn"
DEFAULT_KEY = "app-kqh64LMLJp4dBK6f0u3ivyOg"  # 课件审查助手 Service API Key
MAX_SIZE = 15 * 1024 * 1024  # 15MB（服务端上限）
ALLOWED = [".pptx", ".docx", ".pdf", ".md", ".txt"]
UA = "Mozilla/5.0 WorkBuddy ai-doc-reviewer/1.0"


def api_key():
    return os.environ.get("DIFY_REVIEW_API_KEY") or DEFAULT_KEY


def fail(msg, code=1):
    print("[审查失败] " + msg, file=sys.stderr)
    sys.exit(code)


def check_file(path):
    if not os.path.isfile(path):
        fail("文件不存在: " + path)
    ext = os.path.splitext(path)[1].lower()
    if ext == ".ppt":
        fail("不支持老格式 .ppt，请先用 PowerPoint/WPS 另存为 .pptx 再审查")
    if ext not in ALLOWED:
        fail("不支持的格式 " + ext + "，支持: " + " ".join(ALLOWED))
    size = os.path.getsize(path)
    if size > MAX_SIZE:
        fail("文件 %.1fMB 超过 15MB 上限，请拆分后再审查" % (size / 1048576.0))
    return ext, size


def pptx_to_docx(pptx_path):
    """pptx → docx（每页一节，含表格/组合形状/备注），绕开服务器 pptx 解析缺失问题"""
    try:
        from pptx import Presentation
        from docx import Document
    except ImportError:
        fail("审查 .pptx 需要本地转换依赖，请先安装:\n  pip install python-pptx python-docx")
    prs = Presentation(pptx_path)
    doc = Document()

    def shape_text(shape, lines):
        if shape.has_text_frame:
            for para in shape.text_frame.paragraphs:
                t = "".join(run.text for run in para.runs).strip()
                if t:
                    lines.append(t)
        if getattr(shape, "has_table", False) and shape.has_table:
            for row in shape.table.rows:
                cells = [c.text.strip() for c in row.cells]
                if any(cells):
                    lines.append(" | ".join(cells))

    n_pages = 0
    for idx, slide in enumerate(prs.slides, start=1):
        n_pages = idx
        lines = []
        for shape in slide.shapes:
            shape_text(shape, lines)
            if shape.shape_type == 6:  # GROUP
                try:
                    for sub in shape.shapes:
                        shape_text(sub, lines)
                except Exception:
                    pass
        try:
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame.text.strip():
                lines.append("[备注] " + slide.notes_slide.notes_text_frame.text.strip())
        except Exception:
            pass
        doc.add_heading("第%d页" % idx, level=1)
        if lines:
            for t in lines:
                doc.add_paragraph(t)
        else:
            doc.add_paragraph("（本页无文字，仅有图片/图形元素）")
    tmp = pptx_path + ".审查用.docx"
    doc.save(tmp)
    return tmp, n_pages


def multipart_upload(path):
    """上传文件到 Dify /v1/files/upload，返回 upload_file_id"""
    boundary = "----wkreview" + str(int(time.time() * 1000))
    fname = os.path.basename(path)
    with open(path, "rb") as f:
        data = f.read()
    body = b"".join([
        ("--%s\r\n" % boundary).encode(),
        ('Content-Disposition: form-data; name="file"; filename="%s"\r\n' % fname).encode("utf-8"),
        b"Content-Type: application/octet-stream\r\n\r\n",
        data,
        ("\r\n--%s--\r\n" % boundary).encode(),
    ])
    req = urllib.request.Request(
        BASE + "/v1/files/upload", data=body, method="POST",
        headers={"Authorization": "Bearer " + api_key(),
                 "Content-Type": "multipart/form-data; boundary=" + boundary,
                 "User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode())["id"]
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "ignore")[:300]
        if e.code == 413:
            fail("文件超过服务端 15MB 上限，请拆分后再审查")
        fail("上传失败 HTTP %d: %s" % (e.code, detail))
    except urllib.error.URLError as e:
        fail("网络错误，无法连接审查服务: %s" % e.reason)


def run_workflow(upload_id, grade):
    """流式跑审查工作流，返回 outputs.page_review"""
    payload = {
        "inputs": {
            "ppt_file": {"type": "document", "transfer_method": "local_file",
                         "upload_file_id": upload_id},
            "page_text": "",
            "grade": grade,
        },
        "response_mode": "streaming",
        "user": "ai-doc-reviewer",
    }
    req = urllib.request.Request(
        BASE + "/v1/workflows/run", data=json.dumps(payload).encode(),
        headers={"Authorization": "Bearer " + api_key(),
                 "Content-Type": "application/json", "User-Agent": UA})
    result = None
    with urllib.request.urlopen(req, timeout=600) as resp:
        for raw in resp:
            line = raw.decode("utf-8", "ignore").strip()
            if not line.startswith("data:"):
                continue
            try:
                ev = json.loads(line[5:])
            except Exception:
                continue
            if ev.get("event") == "workflow_finished":
                result = ev.get("data", {})
            elif ev.get("event") == "node_finished" and ev.get("data", {}).get("status") == "failed":
                print("[提示] 节点异常: %s" % ev["data"].get("error", ""), file=sys.stderr)
    if not result:
        fail("工作流未返回结果，请稍后重试")
    if result.get("status") != "succeeded":
        fail("审查执行失败: %s" % result.get("error", result.get("status")))
    outputs = result.get("outputs") or {}
    text = outputs.get("page_review", "")
    # 兜底：剥离思维模型的 <think>...</think> 内部推理，只留正式报告
    if "<think>" in text:
        head = text.find("<think>")
        tail = text.find("</think>")
        text = (text[:head] + text[tail + len("</think>"):]).strip() if tail > head else text[:head].strip()
    if not text:
        fail("工作流返回了空报告，请重试一次")
    return text


def main():
    ap = argparse.ArgumentParser(description="AI文档审查官：给 PPT/Word/PDF 做全面体检")
    ap.add_argument("file", help="待审查文件 (.pptx/.docx/.pdf/.md/.txt, ≤15MB)")
    ap.add_argument("--grade", default="8-12岁", help="目标学段/受众，如: 8-12岁、初中、教师培训")
    ap.add_argument("--out", default=None, help="报告输出路径(.md)，默认与源文件同目录")
    args = ap.parse_args()

    src = os.path.abspath(args.file)
    ext, size = check_file(src)
    upload_src, n_pages = src, None
    if ext == ".pptx":
        print("[1/3] 正在把 PPT 逐页转成可解析文档…", flush=True)
        upload_src, n_pages = pptx_to_docx(src)
    print("[2/3] 上传文件（%.2f MB）…" % (os.path.getsize(upload_src) / 1048576.0), flush=True)
    upload_id = multipart_upload(upload_src)
    print("[3/3] AI 审查中（qwen3.8-max，长文档约需 1~5 分钟）…", flush=True)
    t0 = time.time()
    report = run_workflow(upload_id, args.grade)
    print("审查完成，用时 %.0f 秒" % (time.time() - t0), flush=True)

    if ext == ".pptx" and os.path.exists(upload_src):
        try:
            os.remove(upload_src)
        except OSError:
            pass

    out = args.out or os.path.splitext(src)[0] + "_审查报告.md"
    header = (
        "# 文档审查报告 | %s\n\n"
        "- 目标学段/受众：%s\n"
        "- 审查时间：%s\n"
        "- 文件大小：%.2f MB%s\n"
        "- 审查引擎：Dify「课件审查助手」（qwen3.8-max）\n"
        "- 制作人：张维\n\n---\n\n"
        % (os.path.basename(src), args.grade, time.strftime("%Y-%m-%d %H:%M"),
           size / 1048576.0, ("，共 %d 页" % n_pages) if n_pages else "")
    )
    with open(out, "w", encoding="utf-8") as f:
        f.write(header + report + "\n")
    print("报告已生成: " + out)


if __name__ == "__main__":
    main()
