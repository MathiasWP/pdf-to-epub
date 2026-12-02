import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { readFile, mkdir, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import * as mupdf from 'mupdf';
import { createWorker } from 'tesseract.js';
import { zipSync, strToU8, unzipSync, strFromU8 } from 'fflate';
import { convertPDF } from '../src/extract.js';
import { makeEPUB } from '../src/epub.js';
const output=resolve('../.build/browser-tests');
let ocrWorker;
async function ocr(bytes,options){
  ocrWorker ||= await createWorker('eng',1,{langPath:resolve('dist/vendor/languages'),cacheMethod:'none',gzip:true});
  await ocrWorker.setParameters({tessedit_pageseg_mode:String(options.psm),user_defined_dpi:'300'});
  return (await ocrWorker.recognize(Buffer.from(bytes),{},{text:true,blocks:!!options.blocks})).data;
}
after(async()=>{await ocrWorker?.terminate();});
const plain=book=>book.sections.flatMap(s=>s.blocks).map(b=>b.html||'').join(' ').replace(/<[^>]*>/g,'').replace(/\s+/g,' ');
async function convert(path,options={}){return convertPDF(mupdf,new Uint8Array(await readFile(path)),{filename:path,...options},{ocr});}
async function save(name,book){await mkdir(output,{recursive:true});const epub=makeEPUB(book,zipSync,strToU8);await writeFile(`${output}/${name}.epub`,epub);return epub;}
test('native PDF preserves content, separate chapters, illustration and reflow',async()=>{
  const {book}=await convert('../examples/sample.pdf');
  const expected=JSON.parse(await readFile('../examples/expected.json'));
  assert.deepEqual(book.sections.map(s=>s.title),expected.toc);
  for(const text of expected.required_text)assert.ok(plain(book).includes(text),text);
  assert.ok(book.images.length>=expected.minimum_images);
  assert.ok(plain(book).includes('flow naturally when the font'));
  const epub=await save('sample',book), files=unzipSync(epub);
  assert.equal(strFromU8(files.mimetype),'application/epub+zip');
  assert.equal(new DataView(epub.buffer,epub.byteOffset).getUint16(8,true),0,'mimetype stored uncompressed');
  for(const section of book.sections)for(const block of section.blocks)if(block.type==='image')assert.ok(files[`EPUB/images/${block.image}.png`]);
});
test('scanned PDF runs OCR and recovers text and illustration',async()=>{
  const {book,report}=await convert('tests/fixtures/sample-scan.pdf');
  assert.deepEqual(report.ocrPages,[1,2]);
  assert.ok(plain(book).includes('blue lantern by the harbour'));
  assert.ok(plain(book).includes('every chapter has a place'));
  assert.ok(book.images.length>=1,'scan illustration must not disappear');
  await save('scan',book);
});
for(const [initial,word] of [['W','What'],['M','Mornings']])test(`fragmented ${initial} initial is read from pixels`,async()=>{
  const {book,report}=await convert(`tests/fixtures/initial-${initial}.pdf`);
  assert.ok(plain(book).includes(word+' makes a reader pause'),plain(book));
  assert.equal(report.repairs[0]?.letter,initial);
  assert.ok(!plain(book).includes('V V'));
  await save(`initial-${initial}`,book);
});
test('OCR off rejects scans instead of producing an empty book',async()=>{
  await assert.rejects(convert('tests/fixtures/sample-scan.pdf',{ocr:'off'}),/needs OCR/);
});
test('styles, paragraph indents, margin removal and literal markup survive',async()=>{
  const {book,report}=await convert('tests/fixtures/styles-margins.pdf');
  assert.equal(book.sections.length,4);
  assert.ok(!plain(book).includes('recurring running header'));
  assert.equal(report.removedMargins.length,8);
  const blocks=book.sections[0].blocks;
  assert.ok(blocks.some(b=>b.html?.includes('<em>Italic emphasis survives.</em>')));
  assert.ok(blocks.some(b=>b.html?.startsWith('A separate indented')));
  assert.ok(blocks.some(b=>b.html?.includes('&lt;script&gt;')));
  await save('styles',book);
});
test('two columns are read down each column',async()=>{
  const {book}=await convert('tests/fixtures/columns.pdf');const text=plain(book);
  assert.ok(text.indexOf('LEFT 8:')<text.indexOf('RIGHT 1:'),text);
  await save('columns',book);
});
test('encrypted PDFs require the correct password and can be converted',async()=>{
  await assert.rejects(convert('tests/fixtures/password.pdf'),/password/);
  await assert.rejects(convert('tests/fixtures/password.pdf',{password:'wrong'}),/password/);
  const {book}=await convert('tests/fixtures/password.pdf',{password:'reader',title:'A & B <book>',author:'A "reader"'});
  assert.equal(book.sections.length,2);await save('password',book);
});
test('invalid input produces an actionable failure',async()=>{
  await assert.rejects(convertPDF(mupdf,new TextEncoder().encode('not a PDF')));
});
test('legacy OCR word font sizes do not create spurious chapters or reorder words',async()=>{
  const {book}=await convert('tests/fixtures/legacy-ocr.pdf');
  assert.equal(book.sections.length,1);
  assert.ok(plain(book).includes('A quiet reader opens a book beside the window.'),plain(book));
  assert.ok(plain(book).includes('Ordinary words must not turn into chapter headings.'),plain(book));
  await save('legacy-ocr',book);
});
test('a missing initial does not suppress a section suggested by the page layout',async()=>{
  const {book,report}=await convert('tests/fixtures/legacy-opening.pdf');
  assert.equal(book.sections.length,2);
  assert.equal(book.sections[1].title,'Page 2');
  assert.ok(plain(book).includes('quiet reader opens another chapter'));
  assert.ok(report.issues.some(i=>i.page===2&&i.message.includes('no chapter title')));
  await save('legacy-opening',book);
});
