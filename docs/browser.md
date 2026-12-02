# Browser architecture decision — December 2026

The implemented path uses official MuPDF.js WASM for PDF parsing/rendering, Tesseract.js WASM for OCR, JavaScript layout reconstruction, and fflate for EPUB ZIP packaging. GitHub Pages serves static files; document processing happens on the reader's device.

## Alternatives considered

| Path | Assessment |
| --- | --- |
| Official MuPDF.js + Tesseract.js | Chosen. Uses the same low-level PDF engine family as the desktop app, exposes text geometry/fonts and drawing primitives, runs in workers, and supports an entirely self-hosted static deployment. |
| PDF.js + Tesseract.js | A viable alternative. It would still require a separate reconstruction and EPUB layer. Reusing MuPDF keeps the geometry/rendering concepts closer to the existing repairs. |
| Python through Pyodide / community PyMuPDF-WASM builds | Possible research route, but the existing Python dependency stack does not become browser-compatible simply by compiling the application. The native layout/ONNX package and Pandoc/Java processes require separate work. Not selected for this implementation. |
| Scribe.js | A serious browser OCR/extraction option, including a richer OCR data model and comparison workflow. It is not a drop-in port of our layout/EPUB pipeline. Evaluated through its documentation; not benchmarked against the chosen pipeline, and no quality superiority is claimed. |

Official MuPDF.js exposes [structured text walking](https://mupdf.readthedocs.io/en/latest/reference/javascript/types/StructuredText.html), and its [structured-text options](https://mupdf.readthedocs.io/en/latest/reference/common/stext-options.html) include text, image and vector extraction. [Tesseract.js documentation](https://github.com/naptha/tesseract.js) describes its browser WASM OCR; PDF pages must first be rendered as images. Its [API documentation](https://github.com/naptha/tesseract.js/blob/master/docs/api.md) documents segmentation modes and requesting structured blocks. [PyMuPDF's documentation](https://pymupdf.readthedocs.io/en/latest/rag.html) explains its ONNX-backed layout model. [Scribe.js](https://github.com/scribeocr/scribe.js) documents its browser architecture and OCR model.

## Preserved guarantees and boundaries

- No conversion API or file upload. Same-origin runtime assets, no third-party telemetry, and a restrictive content-security policy.
- Explicit worker readiness before submitting a PDF, because the WASM module initializes asynchronously. Repeated OCR crops use independent transferable buffers so a second read cannot reuse a detached buffer.
- Pixel-based fragmented-initial recovery rather than title- or word-specific substitutions. Original W/M scan fixtures test this across the worker boundary.
- Sequential page processing, bounded raster size, explicit MuPDF object disposal and worker termination on cancellation/completion. The final book and image assets still consume memory proportional to output size.
- Escaped PDF-derived XHTML; generated EPUBs cannot request arbitrary local or remote resources. Preview runs in a sandboxed frame without scripts.
- Automated regression outputs pass EPUBCheck; an individual browser conversion is not independently EPUBCheck-validated. Human proofreading remains a separate step.

The browser implementation is intentionally documented separately from the Python engine's existing corpus results. Those results do not establish browser quality parity.
