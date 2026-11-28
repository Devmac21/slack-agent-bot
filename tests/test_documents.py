import pytest

from slack_agent_bot.documents import UnsupportedFileType, extract_text


def test_pdf(pdf_bytes):
    assert "Hello PDF world" in extract_text("a.pdf", pdf_bytes)


def test_docx(docx_bytes):
    assert "launch date is March 3" in extract_text("a.docx", docx_bytes)


def test_xlsx(xlsx_bytes):
    text = extract_text("a.xlsx", xlsx_bytes)
    assert "[Sheet: Sales]" in text and "EMEA,1200" in text


def test_text_and_truncation():
    assert extract_text("a.txt", b"hello") == "hello"
    assert extract_text("a.txt", b"x" * 50, max_chars=10).endswith("[truncated]")


def test_unsupported():
    with pytest.raises(UnsupportedFileType):
        extract_text("a.exe", b"")
