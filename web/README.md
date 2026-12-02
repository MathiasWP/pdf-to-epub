# Reflow in the browser

**[Open Reflow](https://mathiaswp.github.io/pdf-to-epub/)** — choose a PDF, convert, preview, download. No application installation, Python, account, API key or conversion server. Use a current Safari, Chrome, Firefox or Edge browser. Keep the tab open during conversion.

This is a static website. The PDF and generated EPUB remain in browser memory. Downloaded books are saved only when the reader chooses to save them. Clearing the conversion or closing the page releases the page's references; this is not a secure erasure guarantee. HTTP caches may retain the application and language models, never an uploaded book. The site has no analytics, cookies or persistent document store.

## How it works

1. A module worker loads the official **MuPDF.js 1.28.6** WebAssembly engine. It extracts text, fonts, geometry, bookmarks and images page by page.
2. Scans are rendered at up to 300 DPI, bounded to 14 million pixels per page. **Tesseract.js 7.0.0** runs OCR in a separate worker. English, Norwegian, German, French, Spanish, Italian, Portuguese, Dutch, Swedish and Danish models are served by this site. Language-model hashes are pinned in `languages.sha256.json`.
3. JavaScript reconstructs paragraphs, conservative margin removal, simple columns and chapter navigation. It preserves native emphasis, embedded illustrations and vector figure/table regions. Residual-ink detection attempts to recover illustrations in scans. Fragmented hidden-OCR initials are re-read from cropped pixels, with no book-specific substitutions.
4. **fflate 0.8.3** packages escaped XHTML, navigation, metadata, CSS and images as EPUB 3. The first ZIP entry is the uncompressed EPUB mimetype.

Every runtime dependency is self-hosted. The initial PDF engine is about 10 MB; OCR loads its engine and selected language on demand. The site is about 45 MB including all ten languages and WASM variants. No SharedArrayBuffer, cross-origin isolation headers, server functions or external AI service are required. Relative URLs support GitHub Pages project subpaths.

## Quality and differences from the desktop app

The browser edition is a separate extraction implementation. It does **not** run Python, PyMuPDF Layout's model, Pandoc or Java EPUBCheck. The desktop edition remains available. Layout/OCR quality is not claimed to be identical, and automatic conversion is not the same as a manually proofread edition.

PDF bookmarks are preferred for chapter boundaries. Without them, headings are inferred from typography and text patterns. Legacy OCR font sizes are treated as unreliable. A large opening gap can create a section labelled with its PDF page number when the chapter title is unreadable. Existing OCR is retained where usable; **Conversion settings → Re-read every page** replaces it with fresh OCR, which can also introduce different errors. Decorative letters that are entirely absent from the text layer, scene ornaments, calligraphy, scan italics, irregular columns and complex footnotes remain review cases. Scanned illustrations may be missed or over-detected. Vector tables are preserved as images, not editable tables. Line-end printed hyphens are retained conservatively; soft hyphens are removed.

The downloadable report records OCR pages, repaired initials, removed margin text and page notes. Every result remains `needs_review`. EPUBCheck runs on regression outputs during development and CI, **not** on a reader's book inside the browser. The browser UI does not claim independent format validation or complete proofreading.

Inputs are limited to 150 MB and 2,000 pages. Available browser memory can impose a lower practical limit, especially on mobile devices. Cancelling terminates both conversion and OCR workers. Long scans can take several minutes. This is not an offline-installed PWA: the page and required engine files must be reachable when loaded.

## Development and deployment

Node 24 is used for reproducible builds; it is not needed by readers.

```sh
cd web
npm ci
npm run build
npm run preview
```

Open `http://127.0.0.1:62768/`. Serve `dist/` from any static HTTPS host with `.wasm` served as `application/wasm`. Opening `index.html` directly with `file://` is not supported. Build downloads pinned Tesseract model files, verifies their uncompressed SHA-256 hashes and caches them locally. `dist/` and downloaded dependencies are ignored in Git.

`.github/workflows/pages.yml` tests and builds the static site, then deploys only `web/dist` to GitHub Pages after checks pass. In a fork, enable **Settings → Pages → Source: GitHub Actions**. The source PDF corpus, private books, test outputs and Python app files are excluded from the deployed artifact by construction.

```sh
npm test
npx playwright install --with-deps chromium firefox webkit
npm run test:browser
python3 scripts/validate_epubs.py
```

Node tests exercise the same WASM extraction and EPUB modules. Browser tests exercise the actual worker bridge, OCR, file selection, downloads, preview, cancellation, passwords, scan errors and a mobile viewport in Chromium, Firefox and WebKit. EPUBCheck 5.2.1 validates their saved EPUBs with warnings treated as failures. Original fixtures are committed in `tests/fixtures`; `tests/make_fixtures.py` regenerates them using PyMuPDF. No user book is included.

See [browser architecture research](../docs/browser.md) and the site's [dependency licenses and corresponding source links](src/licenses.html).
