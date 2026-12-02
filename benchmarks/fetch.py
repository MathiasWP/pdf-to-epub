"""Download the declared public corpus and verify hashes; nothing is redistributed."""
import hashlib
import json
from pathlib import Path
import urllib.request

import pymupdf

ROOT = Path(__file__).resolve().parent


def main():
    manifest = json.loads((ROOT / 'corpus-sources.json').read_text())
    for book in manifest['documents']:
        for item in book['files']:
            path = ROOT / item['path']
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists():
                print(f'Downloading {path.name}…', flush=True)
                request = urllib.request.Request(item['url'], headers={'User-Agent': 'Reflow-benchmark/0.2'})
                with urllib.request.urlopen(request, timeout=90) as response:
                    data = response.read(100 * 1024 * 1024)
                if hashlib.sha256(data).hexdigest() != item['sha256']:
                    raise SystemExit(f'{path.name}: the upstream file has changed; review provenance before updating its hash.')
                path.write_bytes(data)
            if hashlib.sha256(path.read_bytes()).hexdigest() != item['sha256']:
                raise SystemExit(f'{path.name}: checksum mismatch. Remove that local download and try again.')
            print(f'Verified {path.name}', flush=True)
    for item in manifest['derived_files']:
        path = ROOT / item['path']
        if path.exists():
            continue
        first, last = item['source_pdf_pages_1_based']
        with pymupdf.open(ROOT / item['derived_from']) as source, pymupdf.open() as out:
            if 'simulated-scan' in path.name:
                for original in list(source)[first-1:last]:
                    page = out.new_page(width=original.rect.width, height=original.rect.height)
                    page.insert_image(page.rect, stream=original.get_pixmap(dpi=150).tobytes('png'))
            else:
                out.insert_pdf(source, from_page=first-1, to_page=last-1)
                outline = [[level, title, page-first+1] for level, title, page in source.get_toc()
                           if first <= page <= last]
                if outline:
                    base = min(row[0] for row in outline)
                    for row in outline:
                        row[0] -= base-1
                    out.set_toc(outline)
            out.save(path, garbage=4, deflate=True)
            print(f'Created {path.name} ({len(out)} pages)', flush=True)
    print('Corpus ready. These files stay in ignored benchmarks/downloads/.')


if __name__ == '__main__':
    main()
