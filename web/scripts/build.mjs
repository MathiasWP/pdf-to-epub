import { mkdir, cp, readFile, writeFile, readdir } from 'node:fs/promises';
import { gzipSync, gunzipSync } from 'node:zlib';
import { createHash } from 'node:crypto';
import { fileURLToPath } from 'node:url';
process.chdir(fileURLToPath(new URL('..', import.meta.url)));
await mkdir('dist/vendor', { recursive: true });
await cp('src', 'dist', { recursive: true });
await cp('node_modules/mupdf/dist', 'dist/vendor/mupdf', { recursive: true, filter: p => !/\.(br|ts)$/.test(p) });
await mkdir('dist/vendor/tesseract', { recursive: true });
for (const name of ['tesseract.esm.min.js', 'worker.min.js', 'tesseract.min.js.LICENSE.txt', 'worker.min.js.LICENSE.txt']) {
  await cp(`node_modules/tesseract.js/dist/${name}`, `dist/vendor/tesseract/${name}`);
}
for (const name of await readdir('node_modules/tesseract.js-core')) {
  if (/-lstm\.wasm(\.js)?$/.test(name) || name === 'LICENSE') await cp(`node_modules/tesseract.js-core/${name}`, `dist/vendor/tesseract/${name}`);
}
await cp('node_modules/fflate/esm/browser.js', 'dist/vendor/fflate.js');
await cp('node_modules/fflate/LICENSE', 'dist/vendor/fflate-LICENSE');
await cp('../LICENSE', 'dist/LICENSE');
await cp('node_modules/tesseract.js/LICENSE.md', 'dist/vendor/tesseract-LICENSE');
await mkdir('.cache', { recursive: true });
await mkdir('dist/vendor/languages', { recursive: true });
const hashes = {};
const expected = JSON.parse(await readFile('languages.sha256.json', 'utf8'));
for (const lang of ['eng','nor','deu','fra','spa','ita','por','nld','swe','dan']) {
  const name = `${lang}.traineddata.gz`;
  let data;
  try { data = await readFile(`.cache/${name}`); }
  catch {
    const response = await fetch(`https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/${lang}.traineddata`);
    if (!response.ok) throw Error(`Language download failed: ${response.status} (${lang})`);
    data = gzipSync(new Uint8Array(await response.arrayBuffer()));
    await writeFile(`.cache/${name}`, data);
  }
  hashes[name] = createHash('sha256').update(data).digest('hex');
  if (createHash('sha256').update(gunzipSync(data)).digest('hex') !== expected[lang]) throw Error(`Language checksum mismatch: ${lang}`);
  await writeFile(`dist/vendor/languages/${name}`, data);
}
await writeFile('dist/vendor/languages/SHA256.json', JSON.stringify(hashes, null, 2));
await cp('../examples/sample.pdf', 'dist/sample.pdf');
await writeFile('dist/.nojekyll', '');
console.log('Static website built in web/dist. All runtime assets are served locally.');
