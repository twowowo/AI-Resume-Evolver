"""导出 Word —— Markdown 块解析与 DOCX 生成回读"""

import pytest
from docx import Document

from src.utils.exporter import _parse_markdown, export_resume

SAMPLE_MD = (
    "# 王玉栋 - 个人简历\n\n"
    "## 个人基础信息\n"
    "- **姓名**：王玉栋\n"
    "- 电话：13900001111\n\n"
    "## 项目经历\n"
    "1. 校园二手交易平台\n"
    "2. 智能课表助手\n\n"
    "普通段落。\n"
)


def test_parse_markdown_blocks():
    blocks = _parse_markdown(SAMPLE_MD)
    types = [b.block_type for b in blocks]

    assert types[:2] == ["h1", "h2"]
    assert "ul" in types
    assert "ol" in types
    assert "p" in types

    heading = next(b for b in blocks if b.block_type == "h1")
    assert heading.text == "王玉栋 - 个人简历"


def test_parse_markdown_empty():
    assert _parse_markdown("") == []
    assert _parse_markdown(None) == []


def test_export_docx_roundtrip(tmp_path):
    out = tmp_path / "resume.docx"

    returned = export_resume(SAMPLE_MD, str(out), "docx")

    assert returned.endswith(".docx")
    doc = Document(returned)
    text = "\n".join(p.text for p in doc.paragraphs)
    assert "王玉栋" in text
    assert "13900001111" in text
    assert "项目经历" in text
    assert "校园二手交易平台" in text


def test_export_docx_appends_extension(tmp_path):
    returned = export_resume("# 标题\n正文", str(tmp_path / "no_ext"), "docx")

    assert returned.endswith("no_ext.docx")
    assert Document(returned) is not None


def test_export_unsupported_format(tmp_path):
    with pytest.raises(ValueError):
        export_resume("x", str(tmp_path / "x.txt"), "pdfx")
