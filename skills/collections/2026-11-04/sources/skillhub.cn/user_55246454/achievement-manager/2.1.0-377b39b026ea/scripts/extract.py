#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
文本提取脚本
从各种格式文件中提取文本内容
"""

import os
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# 添加脚本目录到路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def extract_from_image(image_path: str) -> str:
    """
    从图片中提取文本（OCR）
    注意：实际OCR由AI通过read工具完成，这里返回占位符
    """
    # 返回文件路径，让AI调用read工具
    return f"[IMAGE_FILE:{image_path}]"


def extract_from_pdf(pdf_path: str) -> Tuple[str, bool]:
    """
    从PDF中提取文本

    返回：(文本内容, 是否需要OCR)
    """
    try:
        import fitz  # PyMuPDF

        doc = fitz.open(pdf_path)
        text_parts = []
        needs_ocr = True

        for page_num, page in enumerate(doc):
            text = page.get_text()
            if text.strip():
                needs_ocr = False
                text_parts.append(f"--- 第{page_num + 1}页 ---\n{text}")

        doc.close()

        if not needs_ocr:
            return ("\n".join(text_parts), False)
        else:
            # PDF是扫描件，需要转图片后OCR
            return ("[PDF_NEEDS_OCR]", True)

    except ImportError:
        print("警告: PyMuPDF未安装，无法直接提取PDF文本")
        return ("[PDF_NEEDS_OCR]", True)
    except Exception as e:
        print(f"PDF提取错误: {e}")
        return ("[PDF_NEEDS_OCR]", True)


def extract_from_docx(docx_path: str) -> str:
    """从Word文档中提取文本"""
    try:
        from docx import Document

        doc = Document(docx_path)
        paragraphs = [para.text for para in doc.paragraphs if para.text.strip()]

        # 提取表格内容
        tables_text = []
        for table in doc.tables:
            for row in table.rows:
                row_text = [cell.text for cell in row.cells]
                tables_text.append(" | ".join(row_text))

        return "\n".join(paragraphs + tables_text)

    except ImportError:
        print("警告: python-docx未安装")
        return "[DOCX_EXTRACTION_FAILED]"
    except Exception as e:
        print(f"Word文档提取错误: {e}")
        return f"[DOCX_EXTRACTION_ERROR: {e}]"


def extract_from_doc(doc_path: str) -> str:
    """
    从旧版Word文档(.doc)中提取文本
    .doc是二进制格式，python-docx不支持
    """
    # 尝试UTF-16LE提取
    try:
        with open(doc_path, "rb") as f:
            content = f.read()
            # 尝试解码
            try:
                text = content.decode("utf-16-le")
                # 清理非打印字符
                text = "".join(c for c in text if c.isprintable() or c in "\n\r\t")
                return text
            except:
                pass
    except Exception as e:
        print(f".doc文件提取错误: {e}")

    return "[DOC_FILE_NEEDS_CONVERSION:请用Word另存为.docx格式]"


def extract_text(file_path: str) -> Dict:
    """
    从文件中提取文本

    返回：
    {
        "success": bool,
        "text": str,
        "needs_ocr": bool,
        "error": str or None
    }
    """
    ext = Path(file_path).suffix.lower()

    result = {
        "success": False,
        "text": "",
        "needs_ocr": False,
        "error": None,
        "file_path": file_path,
        "file_type": ext,
    }

    try:
        if ext in [".png", ".jpg", ".jpeg"]:
            result["text"] = extract_from_image(file_path)
            result["needs_ocr"] = True
            result["success"] = True

        elif ext == ".pdf":
            text, needs_ocr = extract_from_pdf(file_path)
            result["text"] = text
            result["needs_ocr"] = needs_ocr
            result["success"] = True

        elif ext == ".docx":
            result["text"] = extract_from_docx(file_path)
            result["success"] = True

        elif ext == ".doc":
            result["text"] = extract_from_doc(file_path)
            result["success"] = True

        else:
            result["error"] = f"不支持的文件格式: {ext}"

    except Exception as e:
        result["error"] = str(e)

    return result


def pdf_to_images(pdf_path: str, output_dir: str) -> List[str]:
    """
    将PDF转换为图片（用于OCR）

    返回：图片路径列表
    """
    try:
        import fitz

        doc = fitz.open(pdf_path)
        image_paths = []

        for page_num in range(len(doc)):
            page = doc[page_num]
            pix = page.get_pixmap(dpi=150)

            image_path = os.path.join(
                output_dir, f"{Path(pdf_path).stem}_page{page_num + 1}.png"
            )
            pix.save(image_path)
            image_paths.append(image_path)

        doc.close()
        return image_paths

    except ImportError:
        print("错误: PyMuPDF未安装，无法转换PDF为图片")
        return []
    except Exception as e:
        print(f"PDF转图片错误: {e}")
        return []


def check_libreoffice() -> bool:
    """检查LibreOffice是否安装"""
    import subprocess

    try:
        result = subprocess.run(
            ["soffice", "--version"], capture_output=True, text=True, timeout=5
        )
        return result.returncode == 0
    except:
        return False


def convert_docx_to_pdf(docx_path: str, output_dir: str) -> Optional[str]:
    """
    使用LibreOffice将Word转换为PDF

    返回：PDF路径，失败返回None
    """
    if not check_libreoffice():
        print("警告: LibreOffice未安装，无法转换Word为PDF")
        print("请安装LibreOffice: https://www.libreoffice.org/download/")
        return None

    import subprocess

    try:
        result = subprocess.run(
            [
                "soffice",
                "--headless",
                "--convert-to",
                "pdf",
                "--outdir",
                output_dir,
                docx_path,
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )

        if result.returncode == 0:
            pdf_name = Path(docx_path).stem + ".pdf"
            pdf_path = os.path.join(output_dir, pdf_name)
            if os.path.exists(pdf_path):
                return pdf_path

        print(f"转换失败: {result.stderr}")
        return None

    except Exception as e:
        print(f"Word转PDF错误: {e}")
        return None


def main():
    """主函数"""
    if len(sys.argv) < 2:
        print("用法: python extract.py <文件路径>")
        sys.exit(1)

    file_path = sys.argv[1]

    if not os.path.exists(file_path):
        print(f"错误: 文件不存在: {file_path}")
        sys.exit(1)

    result = extract_text(file_path)

    import json

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
