import { previewHTML } from './epub.js';
import { escapeXML } from './book.js';
const $=id=>document.getElementById(id);
const languages={en:'eng',nb:'nor',de:'deu',fr:'fra',es:'spa',it:'ita',pt:'por',nl:'nld',sv:'swe',da:'dan'};
let file=null,job=null,urls=[];
function url(data,type){const value=URL.createObjectURL(new Blob([data],{type}));urls.push(value);return value;}
function clearURLs(){for(const value of urls)URL.revokeObjectURL(value);urls=[];$('book-preview').removeAttribute('srcdoc');}
function state(name){for(const id of ['convert-form','progress-section','result-section','failure-section'])$(id).hidden=id!==name;$('sample-button').disabled=name==='progress-section';}
function choose(selected){
  $('form-error').hidden=true;
  if(!selected)return;
  if(!/\.pdf$/i.test(selected.name)){showFormError('Choose a PDF file.');return;}
  if(selected.size>150*1024*1024){showFormError('This file exceeds 150 MB. Split it into smaller PDFs first.');return;}
  file=selected;$('file-label').textContent=file.name;$('file-detail').textContent=`${(file.size/1024/1024).toFixed(1)} MB · Ready to convert`;
  $('drop-zone').classList.add('has-file');$('convert-button').disabled=false;
}
function showFormError(message){$('form-error').textContent=message;$('form-error').hidden=false;}
function reset(){stop(job);job=null;clearURLs();file=null;$('convert-form').reset();$('file-label').textContent='Drop your PDF here';$('file-detail').textContent='or choose a file from your computer';$('drop-zone').classList.remove('has-file');$('convert-button').disabled=true;$('form-error').hidden=true;state('convert-form');}
async function stop(active){if(!active)return;active.cancelled=true;active.worker?.terminate();try{await(await active.ocrPromise)?.terminate();}catch{}}
async function readOCR(active,data){
  if(!active.ocrPromise)active.ocrPromise=(async()=>{
    const {default:{createWorker}}=await import('./vendor/tesseract/tesseract.esm.min.js');
    const root=new URL('./vendor/',location.href);
    const worker=await createWorker(languages[active.language]||'eng',1,{
      workerPath:new URL('tesseract/worker.min.js',root).href,
      corePath:new URL('tesseract/',root).href,
      langPath:new URL('languages/',root).href,
      workerBlobURL:false,cacheMethod:'none',gzip:true,
      errorHandler:error=>{if(!active.cancelled)fail(active,String(error));},
      logger:message=>{if(!active.cancelled&&message.status==='recognizing text')$('progress-file').textContent=`${file.name} · OCR ${Math.round(message.progress*100)}%`;}
    });return worker;
  })();
  const worker=await active.ocrPromise;if(active.cancelled)return;
  await worker.setParameters({tessedit_pageseg_mode:String(data.options.psm),user_defined_dpi:'300'});
  const result=await worker.recognize(new Blob([data.png],{type:'image/png'}),{},{text:true,blocks:!!data.options.blocks});
  if(!active.cancelled)active.worker.postMessage({type:'ocr-result',id:data.id,result:result.data});
}
function fail(active,message){if(active!==job||active.cancelled)return;stop(active);$('failure-message').textContent=message;state('failure-section');}
function complete(active,result){
  if(active.cancelled||active!==job)return;
  const {book,report,epub}=result;const name=book.title.replace(/[<>:"/\\|?*\x00-\x1F]/g,' ').trim().slice(0,120)||'book';
  $('download-link').href=url(epub,'application/epub+zip');$('download-link').download=`${name}.epub`;
  $('report-link').href=url(JSON.stringify(report,null,2),'application/json');$('report-link').download=`${name}-review.json`;
  const text=book.sections.map(s=>s.title+'\n\n'+s.blocks.filter(b=>b.html).map(b=>{const e=document.createElement('div');e.innerHTML=b.html;return e.textContent;}).join('\n\n')).join('\n\n');
  $('text-link').href=url(text,'text/plain');$('text-link').download=`${name}.txt`;
  const imageURLs=Object.fromEntries(book.images.map(im=>[im.id,url(im.data,'image/png')]));
  $('book-preview').srcdoc=previewHTML(book,imageURLs);
  $('original-link').href=url(file,'application/pdf');
  $('result-name').textContent=book.title;
  $('result-stats').innerHTML=[['chapters',book.sections.length],['images',book.images.length],['pages read',report.pages]].map(([label,n])=>`<div class="stat"><strong>${n}</strong><span>${label}</span></div>`).join('');
  $('quality-note').innerHTML=`<strong>Take a quick look before reading.</strong><p>${escapeXML(report.notes[0])}</p>${report.ocrPages.length||report.existingOCRPages.length?'<p>This book contains scanned pages. OCR can miss letters, punctuation and illustrations.</p>':''}${report.repairs.length?`<p>Re-read ${report.repairs.length} decorative initial(s) from the scan. Check those opening words.</p>`:''}${report.issues.length?`<details><summary>${report.issues.length} page notes</summary><ul>${report.issues.slice(0,50).map(issue=>`<li>Page ${issue.page}: ${escapeXML(issue.message)}</li>`).join('')}</ul>${report.issues.length>50?'<p>More notes are in the downloaded quality report.</p>':''}</details>`:''}`;
  state('result-section');stop(active);
}
async function convert(event){
  event?.preventDefault();if(!file)return;
  clearURLs();state('progress-section');$('progress-stage').textContent='Loading the conversion engine';$('progress-file').textContent=file.name;
  $('progress-fill').style.width='2%';
  const active={cancelled:false,language:$('language').value};job=active;
  try {
    if(!window.Worker||!window.WebAssembly)throw Error('This browser cannot run the conversion engine. Use a recent version of Safari, Chrome, Firefox or Edge.');
    const bytes=await file.arrayBuffer();if(active.cancelled)return;
    const worker=new Worker(new URL('./worker.js',import.meta.url),{type:'module'});active.worker=worker;
    worker.onerror=event=>fail(active,event.message||'The browser ran out of memory or could not load the conversion engine. Try a smaller PDF.');
    worker.onmessage=({data})=>{
      if(active.cancelled||job!==active)return;
      if(data.type==='ready')worker.postMessage({type:'convert',bytes,options:{filename:file.name,title:$('title').value,author:$('author').value,language:active.language,ocr:$('ocr').value,chapterDepth:Number($('chapter-level').value),password:$('password').value}},[bytes]);
      if(data.type==='progress'){$('progress-stage').textContent=data.stage;$('progress-file').textContent=file.name;$('progress-fill').style.width=`${Math.round(data.value*100)}%`;document.querySelector('[role="progressbar"]').setAttribute('aria-valuenow',String(Math.round(data.value*100)));}
      if(data.type==='ocr')readOCR(active,data).catch(error=>{if(!active.cancelled)worker.postMessage({type:'ocr-result',id:data.id,error:error.message});});
      if(data.type==='error')fail(active,data.message);
      if(data.type==='complete')complete(active,data);
    };
  }catch(error){fail(active,error.message);}
}
$('pdf-file').addEventListener('change',e=>choose(e.target.files[0]));
for(const type of ['dragenter','dragover'])$('drop-zone').addEventListener(type,e=>{e.preventDefault();$('drop-zone').classList.add('dragover');});
for(const type of ['dragleave','drop'])$('drop-zone').addEventListener(type,e=>{e.preventDefault();$('drop-zone').classList.remove('dragover');});
$('drop-zone').addEventListener('drop',e=>choose(e.dataTransfer.files[0]));
$('convert-form').addEventListener('submit',convert);
$('cancel-button').onclick=()=>{stop(job);job=null;state('convert-form');};
$('retry-button').onclick=()=>state('convert-form');
$('another-button').onclick=reset;$('delete-button').onclick=reset;
$('preview-button').onclick=()=>$('preview-dialog').showModal();
$('close-preview').onclick=()=>$('preview-dialog').close();
$('sample-button').onclick=async()=>{try{reset();const response=await fetch('./sample.pdf');if(!response.ok)throw Error('Could not load the sample PDF.');choose(new File([await response.blob()],'Reflow sample.pdf',{type:'application/pdf'}));$('convert-form').requestSubmit();}catch(error){showFormError(error.message);}};
window.addEventListener('pagehide',()=>{stop(job);clearURLs();});
window.addEventListener('beforeunload',e=>{if(job&&!job.cancelled){e.preventDefault();e.returnValue='';}});
