"""Original, redistributable browser regression fixtures; no third-party books."""
from pathlib import Path
import pymupdf

ROOT = Path(__file__).resolve().parents[2]
DEST = Path(__file__).parent / 'fixtures'
DEST.mkdir(exist_ok=True)
with pymupdf.open(ROOT / 'examples/sample.pdf') as source, pymupdf.open() as scan:
    for original in source:
        page = scan.new_page(width=original.rect.width, height=original.rect.height)
        page.insert_image(page.rect, stream=original.get_pixmap(dpi=220).tobytes('png'))
    scan.save(DEST / 'sample-scan.pdf', deflate=True)
for initial, tail, old_tail in [('W', 'hat', 'nat'), ('M', 'ornings', 'ornings')]:
    lines = [tail + ' makes a reader pause beside the window.',
             'Readers can change the text size and keep',
             'the opening word together on every screen.',
             'The next paragraph retains its own words and punctuation.',
             'This original fixture contains enough prose to retain its',
             'existing text layer while repairing only the broken initial.']
    with pymupdf.open() as original:
        page = original.new_page(width=420, height=400)
        page.insert_text((54, 160), initial, fontname='tiro', fontsize=60)
        for i, text in enumerate(lines):
            page.insert_text((122 if i < 3 else 54, 130 + 14 * i), text, fontname='tiro', fontsize=11)
        raster = page.get_pixmap(dpi=300).tobytes('png')
    with pymupdf.open() as scan:
        page = scan.new_page(width=420, height=400)
        page.insert_image(page.rect, stream=raster)
        for i, text in enumerate(lines):
            page.insert_text((122 if i < 3 else 54, 130 + 14 * i), text.replace(tail, old_tail, 1) if i == 0 else text, fontname='tiro', fontsize=11, render_mode=3)
        for at, text in [((58, 130), '\\ \\ /'), ((64, 144), '\\ Y /'), ((70, 158), 'V V')]:
            page.insert_text(at, text, fontname='cour', fontsize=15, render_mode=3)
        scan.save(DEST / f'initial-{initial}.pdf', deflate=True)
with pymupdf.open() as doc:
    for i in range(4):
        p = doc.new_page(width=500, height=600)
        p.insert_text((50, 35), 'A recurring running header', fontsize=10)
        p.insert_text((50, 90), f'Chapter {i+1}', fontsize=22)
        p.insert_text((50, 140), 'An ordinary line with a literal <script> tag.', fontsize=11)
        p.insert_text((50, 154), 'Text continues on the next printed line.', fontsize=11)
        p.insert_text((62, 182), 'A separate indented paragraph remains separate.', fontsize=11)
        p.insert_text((50, 220), 'Italic emphasis survives.', fontname='tiit', fontsize=11)
        p.insert_text((240, 580), str(i+1), fontsize=10)
    doc.save(DEST / 'styles-margins.pdf')
with pymupdf.open(ROOT / 'examples/sample.pdf') as doc:
    doc.save(DEST / 'password.pdf', encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw='reader', owner_pw='owner')
with pymupdf.open() as doc:
    p=doc.new_page(width=600,height=700)
    p.insert_text((50, 60), 'Two columns', fontsize=22)
    for i in range(8):
        p.insert_text((50, 120+i*16), f'LEFT {i+1}: This belongs in the first column.', fontsize=10)
        p.insert_text((330, 120+i*16), f'RIGHT {i+1}: This belongs in the second.', fontsize=10)
    doc.save(DEST / 'columns.pdf')
print(f'Wrote browser fixtures to {DEST}')

lines = ['A quiet reader opens a book beside the window.',
         'The next line carries the sentence across the page.',
         'Ordinary words must not turn into chapter headings.',
         'Every line belongs in the same reading section.',
         'Different hidden font sizes should not change order.']
with pymupdf.open() as original:
    p=original.new_page(width=500,height=500)
    for i,line in enumerate(lines):
        p.insert_text((50,120+i*22),line,fontsize=11)
    raster=p.get_pixmap(dpi=220).tobytes('png')
with pymupdf.open() as scan:
    p=scan.new_page(width=500,height=500)
    p.insert_image(p.rect,stream=raster)
    for i,line in enumerate(lines):
        x=50
        for j,word in enumerate(line.split()):
            size=[8,11,15,9,13][j%5]
            origin=pymupdf.Point(x,120+i*22)
            p.insert_text(origin,word,fontsize=size,render_mode=3,morph=(origin,pymupdf.Matrix(11/size,1)))
            x+=pymupdf.get_text_length(word+' ',fontsize=11)
    scan.save(DEST / 'legacy-ocr.pdf',deflate=True)

# A later chapter can start with lowercase text when OCR lost its initial.
# The converter must preserve that text and infer the section from layout.
opening_lines = ['quiet reader opens another chapter beside the window.', *lines[1:]]
with pymupdf.open() as original:
    p=original.new_page(width=500,height=500)
    for i,line in enumerate(opening_lines):
        p.insert_text((50,320+i*22),line,fontsize=11)
    raster=p.get_pixmap(dpi=220).tobytes('png')
with pymupdf.open(DEST / 'legacy-ocr.pdf') as scan:
    p=scan.new_page(width=500,height=500)
    p.insert_image(p.rect,stream=raster)
    for i,line in enumerate(opening_lines):
        p.insert_text((50,320+i*22),line,fontsize=11,render_mode=3)
    scan.save(DEST / 'legacy-opening.pdf',deflate=True)
