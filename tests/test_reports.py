import pytest
from docx import Document
from pptx import Presentation

from slack_agent_bot.reports import build_report

SECTIONS = [
    {"heading": "Findings", "bullets": ["Revenue up", "Costs flat"]},
    {"heading": "Next steps", "text": "Ship it."},
]


def test_docx(tmp_path):
    path = build_report("docx", "Q3 Summary", SECTIONS, tmp_path)
    assert path.name == "Q3_Summary.docx"
    text = "\n".join(p.text for p in Document(path).paragraphs)
    assert "Findings" in text and "Revenue up" in text and "Ship it." in text


def test_pptx(tmp_path):
    path = build_report("pptx", "Q3 Summary", SECTIONS, tmp_path)
    prs = Presentation(path)
    assert len(prs.slides) == 3
    assert prs.slides[1].shapes.title.text == "Findings"


def test_pptx_splits_long_sections(tmp_path):
    sections = [{"heading": "Long", "bullets": [f"b{i}" for i in range(10)]}]
    prs = Presentation(build_report("pptx", "T", sections, tmp_path))
    assert len(prs.slides) == 3  # title + 2 content slides
    assert prs.slides[2].shapes.title.text == "Long (cont.)"


def test_bad_format(tmp_path):
    with pytest.raises(ValueError):
        build_report("xlsx", "T", SECTIONS, tmp_path)
