"""Layout-aware extraction and conservative, traceable document repairs."""
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from copy import deepcopy
import os
from pathlib import Path
import re
import unicodedata
import urllib.request

LANGUAGES = {"en": "eng", "nb": "nor", "de": "deu", "fr": "fra", "es": "spa",
             "it": "ita", "pt": "por", "nl": "nld", "sv": "swe", "da": "dan"}


def key(text):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold()))


def box_text(box):
    return " ".join("".join(s.get("text", "") for s in line["spans"])
                    for line in (getattr(box, "textlines", None) or []))


def code_markdown(textlines):
    """A book's own Markdown examples must not close our generated code fence."""
    text = '\n'.join(''.join(span['text'] for span in line['spans']).rstrip() for line in textlines)
    longest = max((len(run) for run in re.findall(r'`+', text)), default=0)
    fence = '`' * max(3, longest + 1)
    return fence + '\n' + text + '\n' + fence + '\n\n'


def serialize_markdown(parsed, **options):
    # The pinned layout library has no formatter hook. Scope this adapter to
    # serialization and restore it; each app conversion runs in its own process.
    from pymupdf4llm.helpers import document_layout
    previous = document_layout.code_block_to_md
    document_layout.code_block_to_md = code_markdown
    try:
        return parsed.to_markdown(**options)
    finally:
        document_layout.code_block_to_md = previous


def setup_ocr(language):
    """MuPDF includes the OCR engine; only trained language data is required."""
    import pymupdf
    lang = LANGUAGES.get(language, "eng")
    try:
        existing = pymupdf.get_tessdata()
    except RuntimeError:
        # A fresh machine needs language data, not a separate Tesseract binary:
        # the OCR engine itself is already included with MuPDF.
        existing = None
    if existing and (Path(existing) / f"{lang}.traineddata").is_file():
        return lang
    cache = Path(os.environ.get("REFLOW_CACHE_DIR", Path.home() / ".cache/reflow")) / "tessdata"
    cache.mkdir(parents=True, exist_ok=True)
    # A release tag rather than an unversioned branch keeps OCR reproducible.
    for code in {lang, "eng"}:
        destination = cache / f"{code}.traineddata"
        if not destination.is_file():
            print(f"OCR: downloading {code} language data…", flush=True)
            url = f"https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/{code}.traineddata"
            temporary = destination.with_suffix(".download")
            try:
                with urllib.request.urlopen(url, timeout=60) as response:
                    data = response.read(30 * 1024 * 1024)
                if len(data) < 10000:
                    raise ValueError("The OCR language download was incomplete")
                temporary.write_bytes(data)
                temporary.replace(destination)
            finally:
                temporary.unlink(missing_ok=True)
    os.environ["TESSDATA_PREFIX"] = str(cache)
    return lang


def refresh_scan_ocr(page, language):
    """Replace a scan's old text layer instead of stacking another OCR layer.

    Render first, so sparse visible text is also retained in the page image.
    Keep the page object (and its bookmarks) and never modify the source file.
    """
    import pymupdf

    rotation = page.rotation
    try:
        page.set_rotation(0)
        pixmap = page.get_pixmap(dpi=300, alpha=False, annots=False)
        data = pixmap.pdfocr_tobytes(language=language, tessdata=pymupdf.get_tessdata())
        with pymupdf.open('pdf', data) as recognized:
            # Complete recognition before replacing any content.
            empty = page.parent.get_new_xref()
            page.parent.update_object(empty, '<<>>')
            page.parent.update_stream(empty, b'')
            page.set_contents(empty)
            page.show_pdf_page(page.rect, recognized, 0)
    finally:
        page.set_rotation(rotation)


def repeated_margins(parsed):
    """Remove recurring short margin text that the layout model missed."""
    occurrences = defaultdict(set)
    for page in parsed.pages:
        for box in page.boxes:
            text = box_text(box)
            if len(text) > 100 or not text.strip():
                continue
            if box.y1 < page.height * .16 or box.y0 > page.height * .87:
                signature = re.sub(r"\d+", "#", key(text))
                occurrences[signature].add(page.page_number)
    repeating = {sig for sig, pages in occurrences.items() if len(pages) >= 3}
    removed = []
    for page in parsed.pages:
        kept = []
        sizes = [s.get("size", 0) for b in page.boxes if b.boxclass == "text"
                 for line in (getattr(b, "textlines", None) or []) for s in line["spans"]]
        body_size = Counter(round(s) for s in sizes).most_common(1)
        body_size = body_size[0][0] if body_size else 12
        for box in page.boxes:
            text = box_text(box)
            signature = re.sub(r"\d+", "#", key(text))
            marginal = box.y1 < page.height * .16 or box.y0 > page.height * .87
            # Large chapter headings remain even when also used as running headers.
            sizes = [s.get("size", 0) for line in (getattr(box, "textlines", None) or []) for s in line["spans"]]
            large = bool(sizes) and max(sizes) > body_size * 1.25
            number_only = bool(re.fullmatch(r"(?:\d+|[ivxlcdm]+)", key(text)))
            if marginal and not large and (signature in repeating or number_only):
                removed.append({"page": page.page_number, "text": text})
            else:
                kept.append(box)
        page.boxes = kept
    return removed


def apply_outline(parsed, outline, warnings):
    entries = [row for row in outline if 1 <= row[2] <= parsed.page_count]
    if len(entries) > 4 and len({e[2] for e in entries}) == 1:
        warnings.append("The PDF's bookmarks all point to one page; chapters were inferred from the page content.")
        return 0
    matched = 0
    for level, title, page_number in entries:
        target = key(title)
        candidates = [(SequenceMatcher(None, target, key(box_text(box))).ratio()
                       - .025 * abs(page.page_number - page_number), box)
                      for page in parsed.pages if abs(page.page_number - page_number) <= 2
                      for box in page.boxes if 0 < len(box_text(box)) < 180
                      and box.boxclass not in ("page-header", "page-footer", "picture", "table")]
        if candidates:
            score, box = max(candidates, key=lambda item: item[0])
            if score >= .83:
                box.boxclass, box.header_level = "section-header", min(level, 6)
                matched += 1
    return matched


def promote_chapters(parsed):
    """Cover typography must not push actual chapters below the navigation depth."""
    for page in parsed.pages:
        for box in page.boxes:
            text = box_text(box).strip()
            if (box.boxclass == "section-header" and len(text) < 180
                    and re.match(r"^chapter\s+(?:\d+|[ivxlcdm]+|one|two|three|four|five|six|seven|eight|nine|ten)\b", text, re.I)):
                box.header_level = 1
            elif (box.boxclass == "section-header" and box.header_level >= 4
                  and text.endswith(".") and len(text.split()) > 5):
                # Occasional verse lines and introductory sentences share a
                # heading font, but should not become navigation destinations.
                box.boxclass = "text"


def monospaced_fonts(document):
    """Some PDF font descriptors omit FixedPitch; verify actual glyph advances."""
    import pymupdf
    found, seen = set(), set()
    for page in document:
        for info in page.get_fonts():
            xref, name = info[0], info[3].split("+")[-1].casefold()
            if xref in seen:
                continue
            seen.add(xref)
            try:
                data = document.extract_font(xref)[-1]
                if not data:
                    continue
                font = pymupdf.Font(fontbuffer=data)
                chars = [c for c in "ilMWabcdefghijklmnopABCDEFGH1234567890"
                         if font.has_glyph(ord(c), fallback=False)]
                widths = [font.glyph_advance(ord(c)) for c in chars]
                if len(widths) >= 16 and min(widths) > 0 and max(widths) - min(widths) < .005:
                    found.add(name)
            except (RuntimeError, ValueError):
                continue
    return found


def repair_code_spacing(parsed, mono_fonts):
    """Retain gaps and indentation that PDF glyph positions encode, not text spans."""
    from pymupdf import TEXT_FONT_MONOSPACED
    from pymupdf4llm.helpers.document_layout import is_monospaced
    for page in parsed.pages:
        for box in page.boxes:
            lines = getattr(box, "textlines", None) or []
            for line in lines:
                for span in line["spans"]:
                    if span.get("font", "").split("+")[-1].casefold() in mono_fonts:
                        span["flags"] |= TEXT_FONT_MONOSPACED
            if (lines and box.boxclass in ("title", "section-header", "list-item")
                    and is_monospaced(lines)):
                box.boxclass = "text"
            if box.boxclass != "text" or not lines or not is_monospaced(lines):
                continue
            origin = min(s["bbox"][0] for line in lines for s in line["spans"])
            for line in lines:
                spans = line["spans"]
                if not spans:
                    continue
                widths = [(s["bbox"][2] - s["bbox"][0]) / len(s["text"])
                          for s in spans if s["text"] and s["bbox"][2] > s["bbox"][0]]
                if not widths:
                    continue
                width = sorted(widths)[len(widths) // 2]
                cursor, text = origin, ""
                for span in spans:
                    gap = max(0, span["bbox"][0] - cursor)
                    text += " " * min(80, round(gap / max(.1, width))) + span["text"]
                    cursor = span["bbox"][2]
                span = deepcopy(spans[0])
                span["text"] = text
                line["spans"] = [span]


def recover_graphics(document, parsed, scan_pages=()):
    """Keep unrecognised vector illustrations; never convert whole text pages to pictures."""
    import pymupdf
    from pymupdf4llm.helpers.document_layout import LayoutBox
    recovered = []
    for page_layout in parsed.pages:
        page = document[page_layout.page_number - 1]
        # Full-page scan rasters are handled by OCR; they are not individual illustrations.
        drawings = page.get_drawings()
        regions = list(page.cluster_drawings(drawings=drawings))
        if page.number + 1 in scan_pages:
            from .scan_figures import residual_regions
            regions.extend(residual_regions(page, page_layout.boxes))
        for info in page.get_image_info():
            rect = pymupdf.Rect(info["bbox"])
            if rect.get_area() < page.rect.get_area() * .7:
                regions.append(rect)
        regions = sorted(regions, key=lambda rect: rect.get_area(), reverse=True)
        for rect in regions:
            rect = pymupdf.Rect(rect) & page.rect
            if rect.is_empty or rect.width < 30 or rect.height < 20 or rect.get_area() < 900:
                continue
            if rect.get_area() > page.rect.get_area() * .65:
                continue
            # Rounded, filled code/callout backgrounds are decoration, not figures.
            # Real vector diagrams normally contain several independent paths.
            paths = [d for d in drawings if (rect & d["rect"]).get_area() > 0
                     and d["rect"].get_area() < page.rect.get_area() * .8]
            if (paths and page.get_textbox(rect).strip() and
                    all(d.get("fill") and min(d["fill"]) >= .85 and len(d["items"]) <= 8 for d in paths)):
                continue
            represented = any((rect & pymupdf.Rect(b.x0, b.y0, b.x1, b.y1)).get_area() / rect.get_area() > .65
                              for b in page_layout.boxes if b.boxclass in ("picture", "table", "formula"))
            if represented or len(page.get_textbox(rect)) > 300:
                continue
            box = LayoutBox(*rect, boxclass="picture")
            box.image = page.get_pixmap(clip=rect, dpi=160).tobytes("png")
            box.textlines = []
            # Place before the first later block in its column, preserving model reading order.
            at = next((i for i, b in enumerate(page_layout.boxes)
                       if b.y0 >= rect.y1 and b.x1 > rect.x0 and b.x0 < rect.x1), len(page_layout.boxes))
            page_layout.boxes.insert(at, box)
            recovered.append({"page": page.number + 1, "bbox": list(rect)})
    return recovered


def extract_book(document, *, language="en", ocr="auto"):
    import pymupdf
    import pymupdf4llm
    from pymupdf4llm.helpers.document_layout import parse_document
    original_text = [p.get_text() for p in document]
    original_words = [p.get_text("words") for p in document]
    mono_fonts = monospaced_fonts(document)
    raster_pages = [p.number + 1 for p in document
                    if any(pymupdf.Rect(im["bbox"]).get_area() > p.rect.get_area() * .65
                           for im in p.get_image_info())]
    scan_pages = [number for number in raster_pages if len(original_text[number - 1].strip()) < 200]
    existing_ocr_pages = [number for number in raster_pages if number not in scan_pages]
    warnings = []
    if existing_ocr_pages:
        warnings.append(f"{len(existing_ocr_pages)} scanned page(s) already contain text. That existing OCR may contain errors or omit chapter numbers, decorative initials and illustrations. Text coverage does not verify it against the page images.")
    if scan_pages and ocr == "off":
        raise ValueError(f"Pages {scan_pages[:20]} need OCR. Enable automatic reading of scanned pages.")
    print(f"Extracting {document.page_count} pages with layout analysis…", flush=True)
    if scan_pages:
        import pymupdf
        ocr_language = setup_ocr(language)
        print(f"OCR: reading {len(scan_pages)} scanned pages…", flush=True)
        warnings.append(f"OCR was used on {len(scan_pages)} scanned pages. Check names, numbers and illustrations against the PDF.")
        for number in scan_pages:
            refresh_scan_ocr(document[number - 1], ocr_language)
    # OCR only actual scan pages. Re-reading digital diagrams can introduce
    # false text and change the layout model's otherwise sound reading order.
    parsed = parse_document(document, embed_images=True, image_dpi=160,
                            use_ocr=False, show_progress=True)
    raw = serialize_markdown(parsed, header=True, footer=True, embed_images=True)
    title_candidates = [b for p in parsed.pages[:3] for b in p.boxes
                        if b.boxclass == "title" and 2 < len(box_text(b)) < 200]
    suggested_title = box_text(max(title_candidates, key=lambda b: b.max_fontsize)).strip() if title_candidates else None
    removed = repeated_margins(parsed)
    outline_matches = apply_outline(parsed, document.get_toc(), warnings)
    promote_chapters(parsed)
    from .dropcaps import repair_dropcaps
    repaired_dropcaps = repair_dropcaps(document, parsed, language, ocr, warnings)
    repair_code_spacing(parsed, mono_fonts)
    recovered = recover_graphics(document, parsed, scan_pages)
    body_text = []
    for page in parsed.pages:
        figures = [pymupdf.Rect(b.x0, b.y0, b.x1, b.y1) for b in page.boxes
                   if b.boxclass in ("picture", "formula")]
        body_text.extend(w[4] for w in original_words[page.page_number - 1]
                         if not any(pymupdf.Rect(w[:4]) in rect for rect in figures))
    # The model occasionally calls a figure caption a footer. Remove only the
    # corroborated margin repetitions above; never drop a class wholesale.
    chunks = serialize_markdown(parsed, header=True, footer=True, embed_images=True, page_chunks=True)
    # A soft paragraph continuation across a physical PDF page break is one paragraph in an EPUB.
    combined = ""
    vocabulary = Counter(re.findall(r"[^\W\d_]{3,}", " ".join(c["text"] for c in chunks).casefold()))
    for chunk in chunks:
        text = chunk["text"]
        if combined and text:
            left, right = combined.rstrip(), text.lstrip()
            if left and right and left[-1].isalnum() and right[0].isalpha():
                combined = left + " " + right
                continue
            if left.endswith("-") and right and right[0].islower():
                before = re.search(r"([^\W\d_]+)-$", left)
                after = re.match(r"([^\W\d_]+)", right)
                if before and after:
                    word = before[1] + after[1]
                    combined = (left[:-1] if vocabulary[word.casefold()] >= 2 else left) + right
                    continue
        combined += "\n\n" + text
    # Soft hyphens are discretionary print-layout markers, not book content.
    combined = combined.replace("\u00ad\n", "").replace("\u00ad", "")
    combined = re.sub(r"</?mark>", "", combined)
    for tag, marker in (("sup", "^"), ("sub", "~")):
        combined = re.sub(fr"<{tag}>([^<>\n]+)</{tag}>",
                          lambda m: marker + m[1].replace(" ", "\\ ") + marker, combined)
    combined = re.sub(r"^(#{1,6}) (?:\*\*)?(Chapter \d+|CHAPTER [IVXLCDM]+)(?:\*\*)?\s*\n\n#{1,6} (?:\*\*)?([^\n]+?)(?:\*\*)? *$",
                      r"\1 \2: \3", combined, flags=re.MULTILINE)
    invalid = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
    missing = len(invalid.findall(combined))
    if missing:
        combined = invalid.sub("\ufffd", combined)
        warnings.append(f"The extraction contained {missing} unreadable character(s), shown as �. Check the original PDF at these positions.")
    if not re.search(r"^#{1,6} ", combined, re.MULTILINE):
        warnings.append("No chapter headings were detected; the book has a single reading section.")
    return {"markdown": combined.strip() + "\n", "raw": raw, "suggested_title": suggested_title,
            "source_text": "\n".join(original_text), "body_source_text": " ".join(body_text), "warnings": warnings,
            "details": {"ocr_pages": scan_pages, "existing_ocr_pages": existing_ocr_pages,
                        "outline_matches": outline_matches,
                        "removed_margin_items": removed, "recovered_graphics": recovered,
                        "repaired_dropcaps": repaired_dropcaps,
                        "layout_pages": len(parsed.pages)}}
