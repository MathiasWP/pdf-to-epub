"""Recover fragmented decorative initials in an existing, invisible OCR layer."""
from difflib import SequenceMatcher
import io
import re
from statistics import median


def candidates(page):
    """Require a scan, broken strokes, and prose wrapping around a tall initial."""
    import pymupdf

    lines = [("".join(s['text'] for s in line['spans']).strip(), pymupdf.Rect(line['bbox']))
             for block in page.get_text('dict', flags=0)['blocks']
             for line in block.get('lines', [])]
    fragments = [(text, rect) for text, rect in lines
                 if 0 < len(text.replace(' ', '')) <= 6
                 and re.fullmatch(r'[\\/|IVWXYivwxy\s]+', text)]
    seeds = [i for i, (text, _) in enumerate(fragments)
             if ('/' in text or '\\' in text) and not any(c.isalpha() for c in text)]
    if not seeds:
        return []
    if not any(pymupdf.Rect(im['bbox']).get_area() > page.rect.get_area() * .65
               for im in page.get_image_info()):
        return []
    # Native visible text and diagrams must never enter this OCR repair path.
    traces = page.get_texttrace()
    if not traces or any(span['type'] != 3 and span.get('opacity', 1) > 0 for span in traces):
        return []
    words = page.get_text('words')
    heights = [w[3] - w[1] for w in words if len(w[4]) >= 3 and w[4].isalpha()]
    if not heights:
        return []
    body = median(heights)
    found, visited = [], set()
    for seed in seeds:
        if seed in visited:
            continue
        group = {seed}
        rect = pymupdf.Rect(fragments[seed][1])
        while True:
            near = rect + (-body * 1.2, -body * .8, body * 1.2, body * .8)
            additions = {i for i, (_, box) in enumerate(fragments)
                         if i not in group and near.intersects(box)}
            if not additions:
                break
            group.update(additions)
            for i in additions:
                rect |= fragments[i][1]
        visited.update(group)
        if not (1.8 * body <= rect.height <= 7 * body
                and .7 * body <= rect.width <= 7 * body
                and rect.width / rect.height <= 2.5):
            continue
        adjacent = [w for w in words if w[4].isalpha()
                    and rect.x1 + 1 <= w[0] <= rect.x1 + 3 * body
                    and rect.y0 - .3 * body <= w[1] <= rect.y0 + 1.5 * body]
        if not adjacent:
            continue
        word = min(adjacent, key=lambda w: (w[1], w[0]))
        # At least one more line of prose must wrap alongside the initial.
        if not any(abs(w[0] - word[0]) < body and word[1] + .7 * body < w[1] < rect.y1
                   and len(w[4]) > 2 for w in words):
            continue
        crop = (rect + (-.6 * body, -.5 * body, .6 * body, .5 * body)) & page.rect
        crop.x1 = min(crop.x1, word[0] - 2)
        tail = (pymupdf.Rect(word[:4]) + (-.3 * body, -.5 * body, .15 * body, .3 * body)) & page.rect
        found.append({'fragments': rect, 'crop': crop, 'tail': tail, 'word': word})
    return found


def read_small_region(page, rect, language, segmentation=13):
    """Raw-line segmentation recognizes initials that full-page OCR skips.

    Use the Tesseract already bundled with our pinned PyMuPDF. The public
    Pixmap wrapper does not expose segmentation mode, so pass one option
    through MuPDF's binding; no separate Tesseract executable is needed.
    """
    import pymupdf

    pixmap = page.get_pixmap(clip=rect, dpi=300, alpha=False)
    options = pymupdf.mupdf.FzPdfocrOptions()
    options.language_set2(language)
    options.datadir_set2(pymupdf.get_tessdata())
    variables = pymupdf.mupdf.FzOptions(f'tessedit_pageseg_mode={segmentation}')
    options.options = variables.m_internal
    stream = io.BytesIO()
    output = pymupdf.JM_new_output_fileptr(stream)
    try:
        pymupdf.mupdf.fz_write_pixmap_as_pdfocr(output, pixmap.this, options)
    finally:
        output.fz_close_output()
    with pymupdf.open('pdf', stream.getvalue()) as recognized:
        return recognized[0].get_text().strip()


def repair_dropcaps(document, parsed, language, ocr, warnings):
    import pymupdf
    from .extract import setup_ocr

    repaired, unresolved = [], []
    ocr_language = None
    for layout in parsed.pages:
        page = document[layout.page_number - 1]
        for candidate in candidates(page):
            word = candidate['word']
            if ocr == 'off':
                unresolved.append(layout.page_number)
                continue
            if ocr_language is None:
                ocr_language = setup_ocr(language)
            try:
                letter = read_small_region(page, candidate['crop'], ocr_language)
                tail = read_small_region(page, candidate['tail'], ocr_language)
                # The source token is alphabetic; cropped neighbouring strokes
                # can appear as punctuation at the edge of this tiny image.
                tail = re.sub(r'^[\W_]+|[\W_]+$', '', tail)
                confirmation = read_small_region(page, candidate['tail'], ocr_language, segmentation=7)
                confirmation = re.sub(r'^[\W_]+|[\W_]+$', '', confirmation)
            except RuntimeError:
                unresolved.append(layout.page_number)
                continue
            # Read both pieces from the image; never guess a word from context.
            if not (len(letter) == 1 and letter.isalpha() and letter.isupper()
                    and tail.isalpha() and abs(len(tail) - len(word[4])) <= 1
                    and SequenceMatcher(None, tail.casefold(), word[4].casefold()).ratio() >= .5):
                unresolved.append(layout.page_number)
                continue
            # A new crop can also confuse rn with m. Keep the existing suffix
            # unless two segmentation modes agree on a same-length correction.
            if tail != confirmation or len(tail) != len(word[4]):
                tail = word[4]
            prefix = re.compile(r'^(\s*)' + re.escape(word[4]) + r'(?=$|\s)')
            spans = [span for box in layout.boxes
                     for line in (getattr(box, 'textlines', None) or []) for span in line['spans']]
            target = [span for span in spans if prefix.match(span['text'])
                      and pymupdf.Rect(span['bbox']).intersects(pymupdf.Rect(word[:4]))]
            if len(target) != 1:
                unresolved.append(layout.page_number)
                continue
            target[0]['text'] = prefix.sub(lambda match: match[1] + letter + tail, target[0]['text'], count=1)
            for box in layout.boxes:
                for line in (getattr(box, 'textlines', None) or []):
                    line['spans'] = [span for span in line['spans']
                                     if not candidate['fragments'].contains(
                                         (pymupdf.Rect(span['bbox']).tl + pymupdf.Rect(span['bbox']).br) / 2)]
                if getattr(box, 'textlines', None):
                    box.textlines = [line for line in box.textlines if line['spans']]
            repaired.append({'page': layout.page_number, 'letter': letter,
                             'original_word_fragment': word[4], 'word': letter + tail,
                             'bbox': list(candidate['crop'])})
    if repaired:
        warnings.append(f"Re-read {len(repaired)} decorative initial(s) from the scanned images. Check the opening words against the PDF.")
    if unresolved:
        warnings.append(f"Possible damaged drop-cap text on pages {sorted(set(unresolved))}; automatic repair was inconclusive. Check these openings against the PDF.")
    return repaired
