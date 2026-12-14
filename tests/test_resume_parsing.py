"""简历多格式解析 —— TXT / DOCX 文本提取"""

from docx import Document

from src.utils.loader import load_docx, load_txt


def test_load_txt_utf8(tmp_path):
    p = tmp_path / "resume.txt"
    p.write_text("  王玉栋\n电话：13900001111  \n", encoding="utf-8")

    text = load_txt(str(p))

    assert "王玉栋" in text
    assert "13900001111" in text
    assert text == text.strip()


def test_load_docx_extracts_text(tmp_path):
    p = tmp_path / "resume.docx"
    doc = Document()
    doc.add_heading("王玉栋 - 个人简历", level=1)
    doc.add_paragraph("个人基础信息：电话 13900001111")
    doc.add_paragraph("项目经历：校园二手交易平台")
    doc.save(str(p))

    text = load_docx(str(p))

    assert "王玉栋" in text
    assert "13900001111" in text
    assert "校园二手交易平台" in text


def test_load_docx_empty_document(tmp_path):
    p = tmp_path / "empty.docx"
    Document().save(str(p))

    assert load_docx(str(p)) == ""
