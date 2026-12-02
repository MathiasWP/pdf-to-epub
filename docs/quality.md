# Conversion quality and reproducibility

Reflow is tested on books, illustrated fiction, programming texts, two-column research papers and clean simulated scans. The sources, editions, licensing notes and SHA-256 hashes are in [corpus-sources.json](../benchmarks/corpus-sources.json). Test downloads and generated copies are not redistributed.

## What the checks establish

- EPUBCheck verifies EPUB 3 packaging and conformance. Built-in checks verify navigation targets and internal resources.
- The original two-page fixture has executable requirements for chapter names, phrases, a caption, an image and Norwegian digital text. A rasterized version separately tests English OCR and illustration recovery.
- Full same-edition PDF/EPUB pairs allow comparison against an independent publisher output. Token recall measures reference words retained; five-word sequence recall is sensitive to local ordering and word breaks. Front matter is retained in these comparisons.
- Body token coverage excludes source text inside picture/formula regions, where labels may correctly remain visual. Raw source coverage is also recorded. Neither score establishes semantic accuracy or complete reading order.
- The interface has been exercised through upload, conversion, download and preview. Automated backend tests exercise real conversion, request restrictions, cancellation, deletion and failed uploads.

Local unit/integration suite: **12 passing tests**. These do not include downloaded copyrighted books; those are an explicit separate benchmark. The GitHub workflow repeats the regression suite on Linux, macOS and Windows with EPUBCheck enabled.

## Observations and limits

Alice's twelve chapters must all appear in the navigation, regardless of cover-font sizes. A Byte of Python's PDF contains 25 bookmarks that all point to page 1; the converter correctly ignores those destinations and derives headings from the pages instead. Pale code backgrounds must not appear as additional pictures. Whole-book reference comparisons and final corpus counts are recorded in the accompanying benchmark results.

The Docling paper contains text inside screenshots and diagrams. Much of that remains inside images: raw source-word coverage is approximately 57%, while body text coverage is approximately 98%. This is why raw token coverage is not an overall quality score.

The BERT paper remains a stress case: approximately 94.5% body-token coverage triggers a review warning. Mathematical notation, small table entries and complex footnotes are not reliably reconstructed as semantic EPUB content. Do not treat format validation as proof that these elements are correct.

The scan benchmark is deliberately a clean 150 DPI rasterization, not a degraded historical scan. The illustration regression uses a separate 220 DPI rasterization. They establish the OCR path and figure recovery on those fixtures; skewed, blurred, multilingual or handwritten material is not covered. Norwegian is selectable but Norwegian OCR quality has not been established; digital Norwegian text is explicitly tested.

No physical Kindle/Kobo device was used. Browser preview and EPUBCheck cover layout and format checks; inspect the result in your own reader, particularly at larger font sizes. Code is reading material here, not guaranteed executable source.

## Re-run

```sh
.venv/bin/python benchmarks/fetch.py
.venv/bin/python benchmarks/run.py --name review-1
```

To run a smaller subset, add `--cases alice byte-full`. The benchmark writes logs, per-book reports and a JSON summary under `benchmarks/runs/NAME/`. `extractor_sha256` identifies the extraction code used. The runner detects EPUBCheck in the local vendor directory, `EPUBCHECK_JAR`, or the launcher's default cache; if none is installed, results explicitly say `not_run`.

Recreated excerpt PDFs may have different binary hashes because PDF identifiers and creation metadata vary; their source hashes, page ranges and raster DPI are declared. Metrics are not statistically representative of all PDFs. Local timings include concurrent work and should not be interpreted as controlled performance benchmarks.
## Recorded corpus results

The latest successful evaluation contains **11 conversion cases / 1,155 pages**, including excerpts and a simulated scan. All pass EPUBCheck. The seven full source PDFs account for 1,107 pages. [Machine-readable results](corpus-results.json) include versions, warnings and structural checks.

| Case | Pages | Images | TOC entries | Body token coverage |
| --- | ---: | ---: | ---: | ---: |
| progit-chapter1 | 16 | 7 | 25 | 99.53% |
| thinkpython-chapters | 20 | 0 | 27 | 98.63% |
| byte-basics | 9 | 1 | 25 | 99.28% |
| docling-paper | 9 | 7 | 19 | 98.31% |
| bert-paper | 16 | 4 | 35 | 94.51% |
| scan | 3 | 0 | 6 | OCR: no source text layer |
| alice | 102 | 4 | 31 | 98.25% |
| byte-full | 130 | 10 | 294 | 99.42% |
| progit-full | 501 | 195 | 543 | 99.57% |
| thinkpython-full | 244 | 31 | 258 | 98.91% |
| alice-illustrated | 105 | 56 | 24 | 91.17% |

### Independent publisher EPUB comparisons

| Book | Reference words | Word recall | Five-word sequence recall |
| --- | ---: | ---: | ---: |
| alice | 27,751 | 99.99% | 99.89% |
| byte-full | 39,820 | 99.73% | 98.51% |
| progit-full | 147,417 | 99.94% | 99.49% |

Pro Git additionally requires all main chapters, appendices and the index in navigation, plus at least 30 real code blocks. Both Alice editions require all twelve chapter numbers. These checks caught failures that high word-overlap scores did not reveal.

The Adobe Alice edition includes recurring navigation/interface text. Removing that clutter lowers its raw/body overlap scores; these metrics still include the removed margin text. Treat its two-page spreads as a review case, not as an established quality guarantee.
