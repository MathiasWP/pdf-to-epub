# Reflow · PDF to EPUB

Turn a PDF into a **reflowable EPUB 3** with chapters, a clickable table of contents and embedded illustrations. Choose a file, convert it, preview it, and download your book. Runs on your computer; no account, subscription or API key.

![Reflow conversion interface](docs/app-preview.png)

## Use it in your browser

**[Open Reflow — no installation](https://mathiaswp.github.io/pdf-to-epub/)**

Choose a PDF and download a reflowable EPUB. PDF parsing, OCR and EPUB creation run on your device using WebAssembly and JavaScript. Your PDF is never uploaded. Chapters, images, a reading preview and a review report are included.

The browser edition has its own layout implementation; complex PDFs and scans still need review. It does not run the desktop layout model or Java EPUBCheck. See [browser features, limitations and development instructions](web/README.md).

## Install the desktop edition

1. [Download Reflow](https://github.com/MathiasWP/pdf-to-epub/releases/download/v0.2.1/Reflow-v0.2.1.zip) and unzip it.
2. On **macOS**, double-click **Start Reflow.command**. On **Windows**, double-click **Start Reflow.bat**. On **Linux**, run `bash 'Start Reflow.command'`.
3. Reflow opens in your browser. Drop in a PDF and choose **Convert to EPUB**.

Install [Python 3.13](https://www.python.org/downloads/) first if you do not have Python 3.11–3.13. The launcher creates an isolated environment and installs the conversion engine on its first run; allow a few minutes and several hundred MB of disk space. Keep its terminal window open while using the app. Press Ctrl+C there to stop it.

The launcher also sets up **EPUBCheck** when Java 8 or newer is available. Without Java, conversion and built-in book checks still work; the result clearly distinguishes them from full EPUB format validation. The tested EPUBCheck version is 5.2.1.

## Desktop features

- Adjustable text and headings, plus chapter navigation and embedded images.
- Layout analysis for paragraphs and columns, with recurring page numbers and headers removed conservatively.
- Automatic OCR for image-only or nearly image-only pages. Ten language choices, including English and Norwegian.
- Image-based recovery of fragmented decorative initials in an existing invisible OCR layer, with repairs recorded for review. Refreshing a sparse scan replaces the old text layer to prevent duplicate text.
- A reading preview, editable Markdown and a quality report.
- One conversion at a time, progress stages, cancellation, and a button to delete that conversion's local copies.
- A 150 MB input limit in the browser interface. The command line has no app-imposed file-size limit.

PDFs are printing instructions, so reconstruction is imperfect. Ordinary prose is the strongest case. Check complex tables, equations, footnotes, code indentation and OCR characters against the original. A valid EPUB is not proof that every paragraph was reconstructed correctly. Reflow does not summarize, rewrite or invent missing text.

Scanned books can already contain an inaccurate, invisible OCR layer. Reflow now identifies these pages in its report. Automatic conversion still needs review for missing chapter numerals, completely omitted initials, scene ornaments, calligraphy, italic emphasis and numbered lists spanning pages. High text overlap with an old OCR layer cannot establish that those details survived. These are separate failure cases from fragmented initial strokes; the initial repair does not claim to solve them all.

## Desktop corpus tests

The development corpus includes **Pro Git**, **A Byte of Python**, **Think Python**, two editions of **Alice's Adventures in Wonderland**, the **BERT** paper and the **Docling** report. Three books have same-edition publisher EPUBs for comparison. A rasterized scan and an original illustrated fixture exercise OCR and image recovery.

See [test results and methodology](docs/quality.md), [engine research](docs/research.md), and the [source/provenance manifest](benchmarks/corpus-sources.json). Downloaded books and converted copies are **not** in this repository.

## Desktop privacy and local files

PDF conversion is local. Installation, first-use OCR language downloads and optional validator setup need internet access. Documents are not sent to an AI service. The app listens only on `127.0.0.1`, checks requests against a session token, and isolates its preview from scripts. PDF text cannot tell the EPUB builder to fetch external images or read arbitrary local files.

Conversion copies live in `~/.reflow/` by default. Use **Conversion details → Delete this conversion from my computer** after downloading, or remove the contents of that folder when the app is stopped. Files remain across restarts; the browser's job list is session-only. `REFLOW_DATA_DIR` or `reflow --data-dir PATH` changes the location. Original PDFs remain unchanged. Downloaded OCR/validator files live in `~/.cache/reflow/`.

## Command line

For a source checkout:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/reflow
```

Or convert directly (Windows uses `.venv\Scripts\`):

```sh
.venv/bin/pdf-to-epub my-book.pdf --out output/my-book \
  --title 'My Book' --author 'The Author' --language en
```

The output folder must be new. Options include `--ocr off`, `--chapter-level 2`, `--epubcheck /path/to/epubcheck.jar`, and `--expect expected.json`. EPUBCheck is also detected through `EPUBCHECK_JAR` or an `epubcheck` executable in PATH.

| Output | Purpose |
| --- | --- |
| `book.epub` | Reflowable EPUB 3 |
| `preview.html` | Self-contained browser preview |
| `content.md` | Extracted and repaired Markdown, with embedded images |
| `extracted.md` | Raw extraction before document repairs |
| `report.json` | Content coverage, navigation, images, repairs and validation |
| `epubcheck.txt` | Conformance validator log, when run |
| `metadata.json`, `book.css`, `content.ast.json` | Metadata, reading styles and sanitized builder input |

A successful conversion returns status `needs_review`, preserving the distinction between automated checks and human proofreading. Errors produce a nonzero command-line exit status. The browser never presents a failed conversion as ready.

## Expected output and repeatable tests

The included original [sample PDF](examples/sample.pdf) and [generated sample EPUB](examples/sample.epub) let you try the complete flow. The PDF must preserve two named chapters, both text markers, Norwegian characters, an illustration and its caption. [expected.json](examples/expected.json) specifies that contract:

```sh
.venv/bin/pdf-to-epub examples/sample.pdf --out output/demo \
  --expect examples/expected.json
.venv/bin/python -m pytest -q
```

For your own books, expectations can contain `required_text`, `forbidden_text`, `minimum_images` and an exact ordered `toc` list. Failure leaves a diagnostic report instead of silently passing. Automated tests also cover OCR with a figure, absent metadata, resource safety, real browser-backend conversion, cancellation and deletion. Original synthetic scan fixtures test two different fragmented initials, exclusion of visible slash text, and OCR refresh without duplication on upright and rotated pages. No user book or book-specific correction is included in the tests or converter.

To reproduce the public-book evaluation:

```sh
.venv/bin/python benchmarks/fetch.py
.venv/bin/python benchmarks/run.py --name my-run
```

Downloads are checked against the manifest's SHA-256 hashes. A changed upstream edition stops the downloader for review. Run names must be new. Full-book tests take several minutes; all inputs and outputs remain in ignored folders.

## Implementation and license

Reflow uses PyMuPDF Layout 1.28.2 for document structure, Tesseract for scans, Pandoc for EPUB generation, and EPUBCheck for optional conformance validation. The engine is pinned to a version tested on Intel macOS; upgrading it requires repeating the corpus checks. See [research notes](docs/research.md) for the alternatives evaluated.

Reflow's code is **AGPL-3.0-or-later**; see [LICENSE](LICENSE). Dependencies retain their own licenses, including PyMuPDF's AGPL/commercial terms and Pandoc's GPL. Test-book rights are separately documented in the provenance manifest.
