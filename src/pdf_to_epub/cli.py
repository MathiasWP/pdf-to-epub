"""Local extraction → editable Markdown → EPUB 3 → quality report."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from urllib.parse import urlsplit

from .inspect_epub import check_expectations, inspect_epub, text_coverage
from .extract import extract_book


class ConversionError(Exception):
    pass


def safe_document_ast(pandoc, content):
    """Parse without fetching resources, then allow only embedded image bytes.

    A PDF can contain Markdown-looking text. It must not cause Pandoc to fetch
    remote URLs or read arbitrary local files during conversion.
    """
    # The extractor emits text and image formulas, never TeX. Dollar signs in
    # shell examples and prices must therefore stay literal.
    reader = ("markdown-raw_html-raw_tex-native_divs-native_spans-fenced_divs"
              "-tex_math_dollars-tex_math_single_backslash-tex_math_double_backslash")
    result = subprocess.run([pandoc, str(content), f"--from={reader}", "--to=json"],
                            check=True, capture_output=True, encoding="utf-8")
    document = json.loads(result.stdout)
    removed = 0

    def visible_text(value):
        if isinstance(value, list):
            return ''.join(visible_text(item) for item in value)
        if not isinstance(value, dict):
            return ''
        kind, content = value.get('t'), value.get('c')
        if kind == 'Str':
            return content
        if kind == 'Code':
            return content[1]
        if kind == 'Image':
            return ''
        if kind == 'Link':
            return visible_text(content[1])
        return visible_text(content)

    def visit(node):
        nonlocal removed
        if isinstance(node, list):
            return [visit(child) for child in node]
        if not isinstance(node, dict):
            return node
        kind, value = node.get("t"), node.get("c")
        if kind == 'Header' and not visible_text(value[2]).strip():
            return {'t': 'Para', 'c': visit(value[2])}
        if kind == "Image" and not re.fullmatch(r"data:image/(?:png|jpeg|gif|webp);base64,[A-Za-z0-9+/=\s]+", value[2][0]):
            removed += 1
            return {"t": "Span", "c": [["", [], []], visit(value[1])]}
        if kind == "Link" and urlsplit(value[2][0]).scheme.lower() not in ("http", "https", "mailto"):
            # PDF page links cannot reliably target newly generated EPUB chapters.
            return {"t": "Span", "c": [["", [], []], visit(value[1])]}
        return {key: visit(child) for key, child in node.items()}

    return visit(document), removed


def join_soft_wrapped_paragraphs(markdown):
    """Join plain prose only when an unfinished line continues in lowercase.

    Leave headings, lists, code, images, tables and ambiguous hyphenation alone.
    This is deliberately a limited heuristic; keep the raw extraction for review.
    """
    blocks = re.split(r"\n\s*\n", markdown.strip())
    result = []
    in_code = False
    for block in blocks:
        plain = bool(block.strip()) and not any(c in block for c in "`~#*[]>|<\\")
        plain = plain and not re.match(r"^\s*(?:[-+] |\d+[.)] )", block)
        previous_plain = bool(result) and not any(c in result[-1] for c in "`~#*[]>|<\\")
        previous_plain = previous_plain and not re.match(r"^\s*(?:[-+] |\d+[.)] )", result[-1] if result else "")
        if (not in_code and plain and previous_plain and block.lstrip()[0].islower()
                and result[-1].rstrip()[-1].isalnum()):
            result[-1] = result[-1].rstrip() + " " + block.lstrip()
        else:
            result.append(block)
        if len(re.findall(r"^\s*(?:```|~~~)", block, flags=re.MULTILINE)) % 2:
            in_code = not in_code
    return "\n\n".join(result) + "\n"


def convert(source, output, *, title=None, author=None, language="en", chapter_level=1,
            expected=None, epubcheck=None, ocr="auto", fallback_title=None):
    import pymupdf
    import pypandoc

    source, output = Path(source).resolve(), Path(output).resolve()
    if not source.is_file():
        raise ConversionError(f"PDF not found: {source}")
    # Use a new folder for every run so an existing book or review is never replaced.
    if output.exists():
        raise ConversionError(f"Output folder already exists; choose a new folder: {output}")
    expectations = json.loads(Path(expected).read_text(encoding="utf-8")) if expected else None
    document = pymupdf.open(source)
    try:
        if not document.is_pdf:
            raise ConversionError("Input must be a PDF")
        if document.needs_pass:
            raise ConversionError("The PDF is password protected. Supply an unlocked copy.")
        if not document.page_count:
            raise ConversionError("The PDF has no pages")
        metadata = document.metadata or {}
        infer_title = not title and not metadata.get("title")
        title = title or metadata.get("title") or fallback_title or source.stem
        author = author or metadata.get("author")
        output.mkdir(parents=True)
        extracted = extract_book(document, language=language, ocr=ocr)
        if infer_title and extracted["suggested_title"]:
            title = extracted["suggested_title"]
        markdown = extracted["markdown"]
        if not re.search(r"^#{1,6} ", markdown, re.MULTILINE):
            markdown = "# " + re.sub(r"[\r\n#]", " ", title) + "\n\n" + markdown
        pages = document.page_count
    finally:
        document.close()
    if not markdown.strip():
        raise ConversionError("Extraction returned no content")
    (output / "extracted.md").write_text(extracted["raw"], encoding="utf-8")
    content = output / "content.md"
    content.write_text(markdown, encoding="utf-8")
    book_metadata = {"title": title, "lang": language}
    if author and author.strip():
        book_metadata["author"] = author.strip()
    (output / "metadata.json").write_text(json.dumps(book_metadata, indent=2), encoding="utf-8")
    css = Path(__file__).with_name("book.css")
    shutil.copyfile(css, output / "book.css")
    pandoc = pypandoc.get_pandoc_path()
    document_ast, removed_images = safe_document_ast(pandoc, content)
    document_ast["meta"] = {key: {"t": "MetaString", "c": value} for key, value in book_metadata.items()}
    ast_path = output / "content.ast.json"
    ast_path.write_text(json.dumps(document_ast), encoding="utf-8")
    args = [pandoc, str(ast_path), "--from=json", "--standalone", "--toc",
            "--toc-depth=6", "--fail-if-warnings"]
    print("Building EPUB and preview…", flush=True)
    subprocess.run(args + ["--css", str(output / "book.css"), "--to=epub3", f"--split-level={chapter_level}",
                          "--output", str(output / "book.epub")], check=True, capture_output=True, encoding="utf-8")
    # Images are already embedded data URIs. Re-embedding them made illustrated
    # previews take minutes; only our small, trusted stylesheet needs inlining.
    preview_style = output / "preview-style.html"
    preview_style.write_text("<style>\n" + css.read_text(encoding="utf-8") + "\n</style>", encoding="utf-8")
    subprocess.run(args + ["--to=html5", "--include-in-header", str(preview_style),
                          "--output", str(output / "preview.html")],
                   check=True, capture_output=True, encoding="utf-8")
    print("Validating book structure and content…", flush=True)
    info = inspect_epub(output / "book.epub")
    coverage = text_coverage(extracted["source_text"], info["text"])
    body_coverage = text_coverage(extracted["body_source_text"], info["text"])
    warnings = extracted["warnings"] + ["Review chapter boundaries, reading order, images, tables and footnotes against the PDF."]
    if removed_images:
        warnings.append(f"Ignored {removed_images} non-embedded image references found in the PDF's text.")
    if body_coverage is not None and body_coverage < 0.95:
        warnings.append(f"Only {body_coverage:.1%} of source text outside illustrations appears in the output. Review for omissions.")
    validation = {"status": "not_run", "reason": "Install EPUBCheck or pass --epubcheck /path/to/epubcheck.jar"}
    epubcheck = epubcheck or os.environ.get("EPUBCHECK_JAR")
    validator = (["java", "-jar", str(Path(epubcheck).resolve())] if epubcheck else
                 ([shutil.which("epubcheck")] if shutil.which("epubcheck") else None))
    if validator:
        result = subprocess.run(validator + [str(output / "book.epub")], capture_output=True, encoding="utf-8", errors="replace")
        log = result.stdout + result.stderr
        (output / "epubcheck.txt").write_text(log, encoding="utf-8")
        validation = {"status": "passed" if result.returncode == 0 else "failed",
                      "exit_code": result.returncode, "log": "epubcheck.txt"}
    errors = info["errors"][:]
    expectation_errors = check_expectations(info, expectations) if expectations is not None else []
    if validation["status"] == "failed":
        errors.append("EPUBCheck failed; inspect epubcheck.txt")
    report = {
        "status": "failed" if errors or expectation_errors else "needs_review",
        "source": source.name, "pages": pages, "title": title, "language": language,
        "engine": "pymupdf-layout", "versions": {p: version(p) for p in
                   ("pymupdf", "pymupdf-layout", "pymupdf4llm", "pypandoc_binary")},
        "extraction": extracted["details"],
        "output": {key: value for key, value in info.items() if key not in ("text", "errors")},
        "source_token_coverage": coverage,
        "body_token_coverage": body_coverage,
        "coverage_note": "Token overlap is a heuristic, not a proof of reading order, OCR accuracy or completeness. Body coverage excludes text located inside picture/formula regions; that text may be preserved visually instead.",
        "integrity_errors": errors, "epubcheck": validation,
        "expectations": {"status": ("failed" if expectation_errors else "passed")
                         if expectations is not None else "not_supplied", "errors": expectation_errors},
        "warnings": warnings,
    }
    (output / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    if errors or expectation_errors:
        raise ConversionError(f"Quality checks failed. Inspect {output / 'report.json'}")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--out", type=Path, required=True, help="New output folder; existing folders are refused")
    parser.add_argument("--title")
    parser.add_argument("--fallback-title", help=argparse.SUPPRESS)
    parser.add_argument("--author")
    parser.add_argument("--language", default="en", help="Language tag, e.g. en or nb")
    parser.add_argument("--chapter-level", type=int, choices=range(1, 7), default=1)
    parser.add_argument("--expect", type=Path, help="Expected-content JSON fixture")
    parser.add_argument("--epubcheck", type=Path, help="Path to EPUBCheck's JAR; otherwise try epubcheck in PATH")
    parser.add_argument("--ocr", choices=("auto", "off"), default="auto")
    args = parser.parse_args()
    try:
        report = convert(args.pdf, args.out, title=args.title, author=args.author, language=args.language,
                         chapter_level=args.chapter_level, expected=args.expect, epubcheck=args.epubcheck, ocr=args.ocr,
                         fallback_title=args.fallback_title)
    except Exception as exc:
        detail = (exc.stderr or str(exc)) if isinstance(exc, subprocess.CalledProcessError) else str(exc)
        print(f"Conversion failed: {detail}", file=sys.stderr)
        return 1
    print(f"Created {args.out / 'book.epub'}")
    print(f"{len(report['output']['toc'])} TOC entries; {report['output']['images']} images. "
          f"EPUBCheck: {report['epubcheck']['status']}. Review preview.html and report.json.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
