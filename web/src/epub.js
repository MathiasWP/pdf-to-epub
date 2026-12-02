import { escapeXML as x, blockHTML, bookCSS } from './book.js';
export function makeEPUB(book,zipSync,strToU8) {
  const files={mimetype:[strToU8('application/epub+zip'),{level:0}]};
  const put=(name,text)=>{files[name]=strToU8(text);};
  put('META-INF/container.xml','<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="EPUB/package.opf" media-type="application/oebps-package+xml"/></rootfiles></container>');
  const doc=(title,body)=>`<?xml version="1.0" encoding="UTF-8"?><html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="${x(book.language)}" lang="${x(book.language)}"><head><title>${x(title)}</title><link rel="stylesheet" type="text/css" href="style.css"/></head><body>${body}</body></html>`;
  book.sections.forEach((s,i)=>put(`EPUB/ch${i+1}.xhtml`,doc(s.title,s.blocks.map(b=>blockHTML(b)).join('\n'))));
  put('EPUB/nav.xhtml',doc('Contents',`<nav epub:type="toc" id="toc"><h1>Contents</h1><ol>${book.sections.map((s,i)=>`<li><a href="ch${i+1}.xhtml">${x(s.title)}</a></li>`).join('')}</ol></nav>`));
  const id=globalThis.crypto.randomUUID();
  put('EPUB/package.opf',`<?xml version="1.0" encoding="UTF-8"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="book-id" xml:lang="${x(book.language)}"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="book-id">urn:uuid:${id}</dc:identifier><dc:title>${x(book.title)}</dc:title>${book.author?`<dc:creator>${x(book.author)}</dc:creator>`:''}<dc:language>${x(book.language)}</dc:language><meta property="dcterms:modified">${new Date().toISOString().replace(/\.\d+Z$/,'Z')}</meta><meta property="rendition:layout">reflowable</meta></metadata><manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/><item id="css" href="style.css" media-type="text/css"/>${book.sections.map((s,i)=>`<item id="ch${i+1}" href="ch${i+1}.xhtml" media-type="application/xhtml+xml"/>`).join('')}${book.images.map(im=>`<item id="${im.id}" href="images/${im.id}.png" media-type="image/png"/>`).join('')}</manifest><spine>${book.sections.map((s,i)=>`<itemref idref="ch${i+1}"/>`).join('')}</spine></package>`);
  put('EPUB/style.css',bookCSS);
  for(const im of book.images)files[`EPUB/images/${im.id}.png`]=[im.data,{level:0}];
  return zipSync(files,{level:6});
}
export function previewHTML(book,urls) {
  return `<!doctype html><html lang="${x(book.language)}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><style>${bookCSS}body{max-width:42em;margin:2em auto;padding:0 1.3em;color:#253149;background:white}section{margin:3em 0}nav{font-family:system-ui;font-size:.9em}h1{font-weight:500}</style></head><body><nav><h1>${x(book.title)}</h1><p>${x(book.author)}</p><ol>${book.sections.map((s,i)=>`<li><a href="#ch${i}">${x(s.title)}</a></li>`).join('')}</ol></nav>${book.sections.map((s,i)=>`<section id="ch${i}">${s.blocks.map(b=>blockHTML(b,id=>urls[id])).join('\n')}</section>`).join('')}</body></html>`;
}
