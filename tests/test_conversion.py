import json
from xml.etree import ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

import pymupdf
import pytest

from pdf_to_epub.cli import ConversionError, convert, join_soft_wrapped_paragraphs
from pdf_to_epub.inspect_epub import inspect_epub

ROOT = Path(__file__).resolve().parents[1]


def test_sample_preserves_expected_content_and_separate_chapters(tmp_path):
    output = tmp_path / "book with spaces"
    report = convert(ROOT / "examples/sample.pdf", output, expected=ROOT / "examples/expected.json")
    assert report["expectations"]["status"] == "passed"
    assert report["integrity_errors"] == []
    from collections import Counter
    from pdf_to_epub.inspect_epub import words
    with pymupdf.open(ROOT / "examples/sample.pdf") as pdf:
        missing = Counter(words(" ".join(page.get_text() for page in pdf))) - Counter(words(inspect_epub(output / "book.epub")["text"]))
    assert report["source_token_coverage"] >= 0.98, missing
    assert report["status"] == "needs_review"
    with ZipFile(output / "book.epub") as archive:
        chapter_files = [name for name in archive.namelist() if "/text/ch" in name]
        assert len(chapter_files) == 2
        paragraphs = [" ".join(p.itertext()) for name in chapter_files
                      for p in ET.fromstring(archive.read(name)).iter("{http://www.w3.org/1999/xhtml}p")]
        assert any("flow naturally when the font" in " ".join(p.split()) for p in paragraphs)
    assert (output / "preview.html").is_file()
    from bs4 import BeautifulSoup
    preview = BeautifulSoup((output / "preview.html").read_text(encoding="utf-8"), 'html.parser')
    assert not preview.select('link[rel="stylesheet"]')
    assert all(image['src'].startswith('data:image/') for image in preview.find_all('img'))


def test_existing_output_is_never_overwritten(tmp_path):
    marker = tmp_path / "my-book.txt"
    marker.write_text("keep this")
    with pytest.raises(ConversionError, match="already exists"):
        convert(ROOT / "examples/sample.pdf", tmp_path)
    assert marker.read_text() == "keep this"


def test_missing_expected_content_fails_and_saves_report(tmp_path):
    expectations = tmp_path / "expected.json"
    expectations.write_text(json.dumps({"required_text": ["the absent sentinel"]}))
    with pytest.raises(ConversionError, match="Quality checks failed"):
        convert(ROOT / "examples/sample.pdf", tmp_path / "output", expected=expectations)
    report = json.loads((tmp_path / "output/report.json").read_text())
    assert report["status"] == "failed"
    assert report["expectations"]["status"] == "failed"


def test_scanned_pdf_requests_ocr_instead_of_silent_empty_book(tmp_path):
    with pymupdf.open(ROOT / "examples/sample.pdf") as source:
        image = source[0].get_pixmap().tobytes("png")
    with pymupdf.open() as scan:
        page = scan.new_page()
        page.insert_image(page.rect, stream=image)
        scan.save(tmp_path / "scan.pdf")
    with pytest.raises(ValueError, match="need OCR"):
        convert(tmp_path / "scan.pdf", tmp_path / "output", ocr="off")
    assert not (tmp_path / "output/book.epub").exists()


def test_missing_embedded_image_is_detected(tmp_path):
    convert(ROOT / "examples/sample.pdf", tmp_path / "good")
    broken = tmp_path / "broken.epub"
    with ZipFile(tmp_path / "good/book.epub") as source, ZipFile(broken, "w") as target:
        for entry in source.infolist():
            if not entry.filename.endswith(".png"):
                target.writestr(entry, source.read(entry.filename))
    assert any("Missing manifest resource" in e for e in inspect_epub(broken)["errors"])


def test_prose_repair_preserves_structured_blocks():
    source = "# Heading\n\ntext\n\n- list item\n\ncontinuation\n\n```python\nvalue\n\nnext_value\n```\n\nDone.\n\nnext paragraph\n"
    assert join_soft_wrapped_paragraphs(source) == source


def test_scan_ocr_preserves_english_text_and_the_illustration(tmp_path):
    with pymupdf.open(ROOT / 'examples/sample.pdf') as source, pymupdf.open() as scan:
        for original in source:
            page = scan.new_page(width=original.rect.width, height=original.rect.height)
            page.insert_image(page.rect, stream=original.get_pixmap(dpi=220).tobytes('png'))
        scan.save(tmp_path / 'scan.pdf')
    report = convert(tmp_path / 'scan.pdf', tmp_path / 'output')
    info = inspect_epub(tmp_path / 'output/book.epub')
    assert 'blue lantern by the harbour' in info['text']
    assert 'every chapter has a place' in info['text']
    assert info['images'] >= 1
    assert report['extraction']['ocr_pages'] == [1, 2]


def test_text_without_headings_or_author_still_has_a_valid_reading_section(tmp_path):
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((72, 72), 'A simple paragraph without a title or author. This should remain readable.')
        pdf.save(tmp_path / 'plain.pdf')
    convert(tmp_path / 'plain.pdf', tmp_path / 'output')
    metadata = json.loads((tmp_path / 'output/metadata.json').read_text())
    assert 'author' not in metadata
    assert inspect_epub(tmp_path / 'output/book.epub')['toc']


def test_pdf_text_cannot_embed_local_or_remote_resources(tmp_path):
    import pypandoc
    from pdf_to_epub.cli import safe_document_ast
    source = tmp_path / 'unsafe.md'
    source.write_text('![secret](file:///etc/passwd)\n\n![remote](https://example.com/tracker.png)\n\n[bad](javascript:alert)\n\n[reference](https://example.com/)\n\nCost $20 and $30. Shell $HOME and ${vcs_info_msg_0_}.\n\n<div id="footer">\n\n# Later chapter\n\nText must stay in the main reading flow.\n\n##\n\nStill readable.')
    from pdf_to_epub.extract import code_markdown
    code = '```python\nprint("hello")\n```'
    fenced = code_markdown([{'spans': [{'text': line}]} for line in code.splitlines()])
    source.write_text(source.read_text() + '\n\n' + fenced + '\n# Final chapter\n\nOutside the example.')
    ast, removed = safe_document_ast(pypandoc.get_pandoc_path(), source)
    result = json.dumps(ast)
    assert removed == 2
    assert 'file:///' not in result
    assert 'tracker.png' not in result
    assert 'javascript:' not in result
    assert 'https://example.com/' in result
    assert '"Math"' not in result
    assert '$HOME' in result
    assert any(node['t'] == 'Header' for node in ast['blocks'])
    assert not any(node['t'] == 'Div' for node in ast['blocks'])
    assert len([node for node in ast['blocks'] if node['t'] == 'Header']) == 2
    assert any(node['t'] == 'CodeBlock' and node['c'][1] == code for node in ast['blocks'])
