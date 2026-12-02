# Engine research and choices

Research and local experiments: 2 December 2026, Intel Mac, macOS 15.7.9, Python 3.11.5. The goal was a practical local reader tool with no paid API and tolerable first-run setup. This is not a universal ranking of PDF parsers.

| Candidate | Evidence and decision |
| --- | --- |
| **PyMuPDF Layout + PyMuPDF4LLM 1.28.2** | Selected. Bundled layout models, usable Intel Mac wheels and fast local processing. Detected the technical report's section hierarchy substantially better than the original extraction baseline. |
| **Older PyMuPDF4LLM 0.0.27 / PyMuPDF 1.26.7** | Tested baseline. On the first 12 Adobe Alice pages it converted much of the text into images; the newer layout model retained substantially more reflowable text. |
| **Marker 2.2.1, CPU fast mode** | Installed and tested on the original sample, its simulated scan and 12 Adobe Alice pages. Omitted the sample diagram; introduced false non-Latin characters and table classifications on Alice. Useful alternative, but not the default based on these trials. This does not evaluate all Marker modes. |
| **Docling** | Investigated installation and capabilities. Current dependencies lacked compatible Intel Mac wheels in this environment. Not benchmarked, so no comparative accuracy claim. Worth evaluating on supported hardware. |
| **Calibre conversion** | Documentation review. Convenient for ordinary format changes, but its documented PDF limits include columns, vector images, tables and scans. Not used as the extraction core. |
| **Tesseract** | Used through MuPDF's OCR integration. A clean rasterized sample retained the required English phrases. English OCR did not reliably preserve Norwegian characters; selecting the correct language helps but does not establish Norwegian OCR accuracy. |
| **Pandoc + EPUBCheck** | Build standard EPUB 3 from structured content, then independently validate the package. Separate structural validity from fidelity to the source. |

## Measured extraction comparison

Single runs, first 12 pages or all pages if shorter; timings are observations, not controlled speed rankings. The extraction experiment used image files and disabled OCR; the application embeds images and applies additional repairs. Heading/image counts are diagnostics.

| PDF | Pages | Older engine | Layout engine | Observation |
| --- | ---: | ---: | ---: | --- |
| Original sample | 2 | 0.10 s | 1.03 s | Both found two headings and one illustration. |
| Adobe Alice | 12 | 17.00 s | 8.07 s | Text Markdown grew from 2,987 to 12,823 characters; the old engine rendered much more of the text as images. |
| Docling report | 9 | 41.12 s | 21.38 s | Detected headings increased from 1 to 18. |
| Think Python | 12 | 7.01 s | 11.27 s | No clear improvement on these front-matter pages; both still need book-level navigation rules. |

Raw experiment records: [engine-comparison.json](engine-comparison.json).

## Repairs supported by corpus failures

- **Chapters:** typography on covers can otherwise push real chapters down to heading level six. Explicit chapter labels are promoted; navigation includes all heading levels. Verified PDF bookmarks assist heading hierarchy; impossible destinations are ignored.
- **Margins:** remove corroborated short repeating margin text and page numbers. Do not drop everything classified as a footer: that lost an actual figure caption in the original regression fixture.
- **Illustrations:** recover missed vector/raster regions and residual figure ink in clean scans. Exclude pale code/callout backgrounds, which otherwise became duplicate images.
- **Prose and code:** join clear page-boundary continuations, remove discretionary soft hyphens, and repair monospace gaps using glyph positions. Fonts with missing monospace flags are recognized from their actual glyph advances (this restored Pro Git’s code blocks). Code fences grow to safely contain Markdown examples inside books. Ambiguous hyphenation remains conservative. Code should still be checked before execution.
- **OCR:** apply it to scan pages, preserving existing digital text. Incorrect letters and damaged scans still require proofreading.
- **Packaging:** omit empty authors, replace invalid XML characters visibly, and report unreadable glyphs. Keep dollar signs and HTML examples literal so they cannot swallow later chapters into math or HTML containers. Use explicit UTF-8 across platforms. Build from a sanitized Pandoc syntax tree so PDF text cannot request external resources.
- **Coverage:** report raw token overlap and body-only overlap. Text inside a diagram is intentionally represented visually, so a low raw score alone is not necessarily omitted prose. Neither metric proves reading order or semantic accuracy.

## Primary sources

- [PyMuPDF 1.28.2 release and platform files](https://pypi.org/project/PyMuPDF/1.28.2/)
- [PyMuPDF Layout 1.28.2](https://pypi.org/project/pymupdf-layout/1.28.2/)
- [PyMuPDF4LLM documentation](https://pymupdf.readthedocs.io/en/latest/pymupdf4llm/)
- [OCR plugins](https://pymupdf.readthedocs.io/en/latest/pymupdf4llm/ocr-plugins.html)
- [Marker project and licensing](https://github.com/datalab-to/marker)
- [Docling installation](https://docling-project.github.io/docling/getting_started/installation/) and [FAQ](https://docling-project.github.io/docling/faq/)
- [Calibre's PDF conversion limitations](https://manual.calibre-ebook.com/conversion.html#convert-pdf-documents)
- [Tesseract quality guidance](https://tesseract-ocr.github.io/tessdoc/ImproveQuality.html) and [pinned language-data release](https://github.com/tesseract-ocr/tessdata_fast/tree/4.1.0)
- [Pandoc EPUB documentation](https://pandoc.org/epub.html)
- [EPUBCheck](https://www.w3.org/publishing/epubcheck/)
