import * as mupdf from './vendor/mupdf/mupdf.js';
import { zipSync, strToU8 } from './vendor/fflate.js';
import { convertPDF } from './extract.js';
import { makeEPUB } from './epub.js';
const pending=new Map();let sequence=0;
self.onmessage=async({data})=>{
  if(data.type==='ocr-result'){const promise=pending.get(data.id);pending.delete(data.id);if(data.error)promise?.reject(Error(data.error));else promise?.resolve(data.result);return;}
  if(data.type!=='convert')return;
  try {
    const result=await convertPDF(mupdf,new Uint8Array(data.bytes),data.options,{
      progress:progress=>postMessage({type:'progress',...progress}),
      ocr:(png,options)=>new Promise((resolve,reject)=>{const id=++sequence;pending.set(id,{resolve,reject});const copy=png.slice();postMessage({type:'ocr',id,png:copy,options},[copy.buffer]);})
    });
    postMessage({type:'progress',stage:'Packaging your EPUB',value:.98});
    const epub=makeEPUB(result.book,zipSync,strToU8);
    postMessage({type:'complete',...result,epub},[epub.buffer,...result.book.images.map(im=>im.data.buffer)]);
  }catch(error){postMessage({type:'error',message:error.message||String(error)});}
};
// MuPDF initializes with top-level await. Signal readiness so the first message
// cannot arrive before the handler exists in browsers with async module startup.
postMessage({type:'ready'});
