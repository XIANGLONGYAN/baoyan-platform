"""冒烟测试：验证 md_to_docx 与 sample_size 两个脚本行为稳定。

运行：
    PY=$(python scripts/ensure_env.py)
    $PY -m pytest tests/ -q
或直接：
    $PY tests/test_smoke.py
"""
import subprocess
import sys
import pathlib

HERE = pathlib.Path(__file__).resolve().parent.parent
TEMPLATE = HERE / "templates" / "application-form.md"
OUT = HERE / "tests" / "_smoke_output.docx"


def _venv():
    out = subprocess.run(
        [sys.executable, str(HERE / "scripts" / "ensure_env.py")],
        capture_output=True, text=True,
    )
    return out.stdout.strip()


def test_md_to_docx_red_placeholders():
    py = _venv()
    assert py, "ensure_env 未返回 venv 解释器路径"
    if OUT.exists():
        OUT.unlink()
    r = subprocess.run(
        [py, str(HERE / "scripts" / "md_to_docx.py"),
         str(TEMPLATE), str(OUT)],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stderr
    assert OUT.exists()

    import docx
    doc = docx.Document(str(OUT))
    assert len(doc.tables) >= 5, "表格解析异常"
    red = 0
    for p in doc.paragraphs:
        for run in p.runs:
            if str(run.font.color.rgb) == "C00000":
                red += 1
    for t in doc.tables:
        for row in t.rows:
            for c in row.cells:
                for p in c.paragraphs:
                    for run in p.runs:
                        if str(run.font.color.rgb) == "C00000":
                            red += 1
    assert red > 0, "占位符未标红"
    OUT.unlink()


def test_md_to_docx_hr_and_header():
    """水平线不输出字面 ---；表格首行加粗。"""
    py = _venv()
    md = HERE / "tests" / "_hr_test.md"
    dx = HERE / "tests" / "_hr_test.docx"
    md.write_text(
        "## 标题\n\n---\n\n正文【待填：x】。\n\n| 表头 | B |\n|---|---|\n| 1 | 2 |\n",
        encoding="utf-8",
    )
    if dx.exists():
        dx.unlink()
    r = subprocess.run(
        [py, str(HERE / "scripts" / "md_to_docx.py"), str(md), str(dx)],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stderr
    import docx
    doc = docx.Document(str(dx))
    texts = [p.text for p in doc.paragraphs]
    assert not any(t.strip() == "---" for t in texts), "水平线被输出为字面文本"
    assert doc.tables and doc.tables[0].rows[0].cells[0].paragraphs[0].runs[0].bold, "表头未加粗"
    dx.unlink(); md.unlink()


def test_sample_size_ttest():
    py = _venv()
    r = subprocess.run(
        [py, str(HERE / "scripts" / "sample_size.py"),
         "ttest", "--d", "0.8"],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stderr
    assert "每组最小 n = 26" in r.stdout, "t 检验 d=0.8 应为 26/组"


def test_sample_size_ttest_dropout_total():
    """脱落率折算与总动物数打印。"""
    py = _venv()
    r = subprocess.run(
        [py, str(HERE / "scripts" / "sample_size.py"),
         "ttest", "--d", "0.8", "--dropout", "0.1"],
        capture_output=True, text=True,
    )
    assert "每组计划 n = 29" in r.stdout, "d=0.8 + 10% 脱落应为 29/组"
    assert "总动物数 = 58" in r.stdout, "2 组 × 29 应打印总动物数 58"


def test_sample_size_paired():
    """配对 t 检验：dz=0.8 → 15 对。"""
    py = _venv()
    r = subprocess.run(
        [py, str(HERE / "scripts" / "sample_size.py"),
         "paired", "--d", "0.8"],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stderr
    assert "每组最小 n = 15" in r.stdout, "配对 dz=0.8 应为 15 对"


def test_sample_size_anova():
    py = _venv()
    r = subprocess.run(
        [py, str(HERE / "scripts" / "sample_size.py"),
         "anova", "--f", "0.25", "--k", "3"],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stderr
    assert "每组最小 n = 53" in r.stdout, "ANOVA f=0.25,k=3 应为 53/组"


def test_sample_size_prop():
    py = _venv()
    r = subprocess.run(
        [py, str(HERE / "scripts" / "sample_size.py"),
         "prop", "--p1", "0.8", "--p2", "0.4"],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stderr
    assert "每组最小 n = 23" in r.stdout, "prop 0.8 vs 0.4 应为 23/组"


def test_review_report_no_html_tags():
    """review-report 模板不含 <span> 等会被原样导出的 HTML 标签。"""
    rp = HERE / "templates" / "review-report.md"
    assert "<span>" not in rp.read_text(encoding="utf-8"), "模板残留 HTML 标签"


if __name__ == "__main__":
    test_md_to_docx_red_placeholders()
    test_md_to_docx_hr_and_header()
    test_sample_size_ttest()
    test_sample_size_ttest_dropout_total()
    test_sample_size_paired()
    test_sample_size_anova()
    test_sample_size_prop()
    test_review_report_no_html_tags()
    print("冒烟测试全部通过 ✅")
