import { area, union, intersects, median, textOf, assembleBook } from './book.js';

function readPage(page) {
  const text=page.toStructuredText('preserve-images');
  const lines=[], images=[],fonts=new Map(); let line;
  try {
    text.walk({
      beginLine(box,wmode,direction) { line={box:[...box],runs:[],direction}; },
      onChar(c,origin,font,size) {
        let properties=fonts.get(font.pointer);
        if(!properties){properties={bold:font.isBold(),italic:font.isItalic(),mono:font.isMono()};fonts.set(font.pointer,properties);}
        const style={size,...properties};font.destroy();
        const previous=line.runs.at(-1);
        if(previous && previous.size===size && previous.bold===style.bold && previous.italic===style.italic && previous.mono===style.mono) previous.text+=c;
        else line.runs.push({...style,text:c});
      },
      endLine() { if(line.runs.length)lines.push(line); },
      onImageBlock(box,transform,image) { images.push({box:[...box]});image.destroy(); }
    });
  } finally { text.destroy(); }
  return {lines,images};
}
function vectorFigures(page,bounds,lines) {
  const boxes=[],text=page.toStructuredText('vectors');
  try{text.walk({onVector:box=>{if(area(box)<area(bounds)*.65 && (box[2]-box[0]>8||box[3]-box[1]>8))boxes.push({box:[...box],count:1});}});}finally{text.destroy();}
  // Group touching strokes, keeping page borders and isolated rules out.
  for(let i=0;i<boxes.length;i++)for(let j=i+1;j<boxes.length;j++){
    const a=boxes[i].box,b=boxes[j].box;if(intersects([a[0]-3,a[1]-3,a[2]+3,a[3]+3],b)){boxes[i]={box:union(a,b),count:boxes[i].count+boxes[j].count};boxes.splice(j,1);i=-1;break;}}
  return boxes.filter(({box:b,count})=>area(b)>700 && area(b)<area(bounds)*.65 && b[2]-b[0]>25 && b[3]-b[1]>25 &&
    !(count<5 && lines.filter(l=>intersects(l.box,b)).reduce((n,l)=>n+textOf(l).length,0)>40)).map(b=>b.box);
}
function render(mupdf,page,box,dpi=150) {
  const scale=Math.min(dpi/72,Math.sqrt(14000000/Math.max(1,area(box))));
  const bounds=box.map(v=>v*scale).map((v,i)=>i<2?Math.floor(v):Math.ceil(v));
  const pix=new mupdf.Pixmap(mupdf.ColorSpace.DeviceRGB,bounds,false);
  pix.clear(255);
  const device=new mupdf.DrawDevice(mupdf.Matrix.scale(scale,scale),pix);
  try {page.runPageContents(device,mupdf.Matrix.identity);device.close();}
  catch(e){pix.destroy();throw e;} finally{device.destroy();}
  return {pix,scale};
}
function png(mupdf,page,box,dpi=150) {
  const {pix}=render(mupdf,page,box,dpi);
  try{return new Uint8Array(pix.asPNG());}finally{pix.destroy();}
}
function hiddenTextOnly(mupdf,page) {
  let visible=false,hidden=false;
  const d=new mupdf.Device({fillText:(t,m,c,v,a)=>{if(a>0)visible=true;else hidden=true;},strokeText:()=>{visible=true;},ignoreText:()=>{hidden=true;}});
  try{page.runPageContents(d,mupdf.Matrix.identity);d.close();}finally{d.destroy();}
  return hidden&&!visible;
}
function ocrLines(data,scale,origin) {
  const lines=[];
  for(const block of data.blocks||[])for(const paragraph of block.paragraphs||[])for(const line of paragraph.lines||[]) {
    if(!line.text?.trim())continue;
    const b=line.bbox;
    lines.push({box:[b.x0/scale+origin[0],b.y0/scale+origin[1],b.x1/scale+origin[0],b.y1/scale+origin[1]],
      runs:[{text:line.text.trim(),size:(b.y1-b.y0)/scale,bold:false,italic:false,mono:false}],confidence:line.confidence});
  }
  return lines;
}
function normalizeScanLines(lines) {
  // Legacy OCR often assigns a different font size/baseline to each word.
  // Reassemble physical lines before inferring paragraphs or headings.
  const body=median(lines.filter(l=>textOf(l).trim().length>3).map(l=>l.box[3]-l.box[1]));
  const ordinary=lines.filter(l=>l.box[3]-l.box[1]<body*1.8);
  const tall=lines.filter(l=>!ordinary.includes(l));
  const groups=[];
  for(const line of ordinary.sort((a,b)=>(a.box[1]+a.box[3])-(b.box[1]+b.box[3])||a.box[0]-b.box[0])){
    const center=(line.box[1]+line.box[3])/2;
    const group=groups.filter(g=>Math.abs(g.center-center)<body*.55 && line.box[0]<g.box[2]+body*3 && line.box[2]>g.box[0]-body*3).sort((a,b)=>Math.abs(a.center-center)-Math.abs(b.center-center))[0];
    if(group){group.parts.push(line);group.box=union(group.box,line.box);group.center=(group.center*(group.parts.length-1)+center)/group.parts.length;}
    else groups.push({parts:[line],box:[...line.box],center});
  }
  const merged=groups.map(g=>{
    const runs=[];for(const part of g.parts.sort((a,b)=>a.box[0]-b.box[0])){if(runs.length&&!/\s$/.test(runs.at(-1).text)&&!/^\s/.test(part.runs[0].text))runs.push({...part.runs[0],text:' '});runs.push(...part.runs);}
    return {box:g.box,runs};
  });
  for(const line of tall){
    const prefix=textOf(line).trim();
    const target=/^[\p{Lu}][\p{Ll}]{0,2}$/u.test(prefix)?merged.filter(l=>l.box[0]>=line.box[2]-body*.4 && l.box[0]<line.box[2]+body*3 && l.box[1]>=line.box[1]-body*.3 && l.box[1]<=line.box[1]+body*1.8).sort((a,b)=>a.box[1]-b.box[1])[0]:null;
    if(target){target.runs=[...line.runs,{...target.runs[0],text:prefix.length===1?'':' '},...target.runs];target.box=union(line.box,target.box);target.dropcap=true;}
    else merged.push(line);
  }
  return merged;
}
function fragmentCandidates(lines,bounds) {
  const fragments=lines.filter(l=>/^[\\/|IVWXYivwxy\s]{1,12}$/.test(textOf(l).trim()));
  const seeds=fragments.filter(l=>/[/\\]/.test(textOf(l))&&!/[a-z]/i.test(textOf(l)));
  const body=median(lines.filter(l=>textOf(l).length>25).map(l=>l.box[3]-l.box[1]));
  const found=[],visited=new Set();
  for(const seed of seeds) {
    if(visited.has(seed))continue;
    const group=new Set([seed]);let box=[...seed.box],changed=true;
    while(changed){changed=false;const near=[box[0]-body*1.2,box[1]-body*.8,box[2]+body*1.2,box[3]+body*.8];
      for(const l of fragments)if(!group.has(l)&&intersects(near,l.box)){group.add(l);box=union(box,l.box);changed=true;}}
    for(const l of group)visited.add(l);
    const w=box[2]-box[0],h=box[3]-box[1];
    if(h<body*1.8||h>body*7||w<body*.7||w>body*7||w/h>2.5)continue;
    const target=lines.filter(l=>l.box[0]>=box[2]+1 && l.box[0]<=box[2]+body*3 && l.box[1]>=box[1]-body*.3 && l.box[1]<=box[1]+body*1.5 && /^[\p{L}]+\s/u.test(textOf(l))).sort((a,b)=>a.box[1]-b.box[1])[0];
    if(!target || !lines.some(l=>l!==target && Math.abs(l.box[0]-target.box[0])<body && l.box[1]>target.box[1]+body*.7 && l.box[1]<box[3] && textOf(l).length>15))continue;
    found.push({group,box,target,crop:[Math.max(bounds[0],box[0]-body*.6),Math.max(bounds[1],box[1]-body*.5),Math.min(target.box[0]-2,box[2]+body*.6),Math.min(bounds[3],box[3]+body*.5)]});
  }
  return found;
}
async function repairInitials(mupdf,page,data,bounds,ocr,report,number) {
  if(!hiddenTextOnly(mupdf,page))return;
  for(const c of fragmentCandidates(data.lines,bounds)) {
    if(!ocr){report.issues.push({page:number,message:'A decorative initial may be damaged. Enable OCR or compare the opening with the PDF.'});continue;}
    const result=await ocr(png(mupdf,page,c.crop,300),{psm:13,blocks:false});
    const letter=result.text.trim();
    if(!/^[\p{Lu}]$/u.test(letter)){report.issues.push({page:number,message:'The decorative initial could not be read confidently. Check the opening word.'});continue;}
    // Re-read the entire adjacent line. Use a changed suffix only when two
    // segmentation modes agree; never supply a word from a dictionary/title.
    const target=c.target, body=target.box[3]-target.box[1];
    const crop=[target.box[0]-2,Math.max(bounds[1],target.box[1]-body*.4),Math.min(bounds[2],target.box[2]+2),Math.min(bounds[3],target.box[3]+body*.3)];
    const pixels=png(mupdf,page,crop,300);
    const a=(await ocr(pixels,{psm:13,blocks:false})).text.trim().match(/^[\p{L}]+/u)?.[0];
    const b=(await ocr(pixels,{psm:7,blocks:false})).text.trim().match(/^[\p{L}]+/u)?.[0];
    const original=textOf(target).match(/^[\p{L}]+/u)?.[0]||'';
    const tail=a&&a===b&&a.length===original.length?a:original;
    const first=target.runs[0];first.text=letter+first.text.replace(original,tail);
    data.lines=data.lines.filter(l=>!c.group.has(l));
    (data.maskRegions ||= []).push({box:c.box,runs:[{text:'recovered initial'}]});
    report.repairs.push({page:number,letter,original,word:letter+tail});
  }
}
function scanFigures(mupdf,page,bounds,lines) {
  // Detect residual ink after masking recognized lines. The coarse grid is
  // deliberately bounded; full-resolution page images are freed every page.
  const {pix,scale}=render(mupdf,page,bounds,90);
  try {
    const w=pix.getWidth(),h=pix.getHeight(),pixels=pix.getPixels(),step=5,gw=Math.ceil(w/step),gh=Math.ceil(h/step);
    const mask=new Uint8Array(gw*gh),grid=new Uint8Array(gw*gh);
    for(const l of lines) {
      if(!/[\p{L}\p{N}]/u.test(textOf(l)) || (l.confidence!==undefined&&l.confidence<35))continue;
      const b=l.box;
      for(let y=Math.max(0,Math.floor(((b[1]-bounds[1])*scale-4)/step));y<Math.min(gh,Math.ceil(((b[3]-bounds[1])*scale+4)/step));y++)
        for(let x=Math.max(0,Math.floor(((b[0]-bounds[0])*scale-4)/step));x<Math.min(gw,Math.ceil(((b[2]-bounds[0])*scale+4)/step));x++)mask[y*gw+x]=1;
    }
    for(let y=0;y<h;y+=2)for(let x=0;x<w;x+=2){const k=(y*w+x)*3;if((pixels[k]+pixels[k+1]+pixels[k+2])/3<170)grid[Math.floor(y/step)*gw+Math.floor(x/step)]=1;}
    for(let i=0;i<grid.length;i++)if(mask[i])grid[i]=0;
    const boxes=[];
    for(let i=0;i<grid.length;i++)if(grid[i]) {
      const todo=[i];grid[i]=0;let minX=gw,maxX=0,minY=gh,maxY=0,n=0;
      for(let q=0;q<todo.length;q++){const k=todo[q],x=k%gw,y=Math.floor(k/gw);n++;minX=Math.min(minX,x);maxX=Math.max(maxX,x);minY=Math.min(minY,y);maxY=Math.max(maxY,y);
        for(let dy=-2;dy<=2;dy++)for(let dx=-2;dx<=2;dx++){const xx=x+dx,yy=y+dy,kk=yy*gw+xx;if(xx>=0&&xx<gw&&yy>=0&&yy<gh&&grid[kk]){grid[kk]=0;todo.push(kk);}}
      }
      if(n>35 && maxX-minX>5 && maxY-minY>5 && (maxX-minX)*(maxY-minY)<gw*gh*.65) {
        boxes.push([Math.max(bounds[0],bounds[0]+(minX*step-4)/scale),Math.max(bounds[1],bounds[1]+(minY*step-4)/scale),Math.min(bounds[2],bounds[0]+((maxX+1)*step+4)/scale),Math.min(bounds[3],bounds[1]+((maxY+1)*step+4)/scale)]);
      }
    }
    // Join adjacent pieces of the same figure (e.g. separate chart bars).
    for(let i=0;i<boxes.length;i++)for(let j=i+1;j<boxes.length;j++){
      const a=boxes[i],b=boxes[j];if(intersects([a[0]-22,a[1]-12,a[2]+22,a[3]+12],b)){boxes[i]=union(a,b);boxes.splice(j,1);i=-1;break;}}
    return boxes.slice(0,12);
  }finally{pix.destroy();}
}

export async function convertPDF(mupdf,bytes,options={},hooks={}) {
  const document=mupdf.Document.openDocument(bytes,'application/pdf');
  const pages=[],report={version:'0.3.0',engine:'MuPDF.js 1.28.6 + Tesseract.js 7.0.0',pages:0,ocrPages:[],existingOCRPages:[],repairs:[],issues:[],status:'needs_review'};
  const progress=hooks.progress||(()=>{});
  try {
    if(document.needsPassword()&&!document.authenticatePassword(options.password||''))throw Error('This PDF needs a password. Enter it in Conversion settings and try again.');
    const count=document.countPages();report.pages=count;
    if(!count)throw Error('This PDF has no pages.');
    if(count>2000)throw Error('This PDF exceeds the browser limit of 2,000 pages. Split it into smaller books.');
    const outline=[];
    const flatten=(items,level=1)=>{for(const o of items||[]){if(o.title && o.page>=0 && level<=(options.chapterDepth||1))outline.push({title:o.title,page:o.page+1,level});flatten(o.down,level+1);}};
    flatten(document.loadOutline());
    if(outline.length>4 && new Set(outline.map(o=>o.page)).size===1){outline.length=0;report.issues.push({page:1,message:'The PDF bookmarks all point to the same page. Chapters were inferred from headings.'});}
    const metadata={title:options.title?.trim()||document.getMetaData('info:Title')?.trim()||options.filename?.replace(/\.pdf$/i,'')||'Converted book',author:options.author?.trim()||document.getMetaData('info:Author')?.trim()||'',language:options.language||'en'};
    const ocr=options.ocr==='off'?null:hooks.ocr;
    for(let index=0;index<count;index++) {
      const page=document.loadPage(index),number=index+1;
      try {
        progress({stage:`Reading page ${number} of ${count}`,value:index/count*.9,page:number});
        const bounds=page.getBounds(),width=bounds[2]-bounds[0],height=bounds[3]-bounds[1];
        const data=readPage(page);
        const text=data.lines.map(textOf).join(' '),scan=data.images.reduce((n,im)=>n+area(im.box),0)>area(bounds)*.8 || data.images.some(im=>area(im.box)>area(bounds)*.65);
        const legacyOCR=scan&&hiddenTextOnly(mupdf,page);
        let recognized=false;
        if((scan&&text.trim().length<100)||options.ocr==='always'||(!text.trim()&&data.images.length)) {
          if(!ocr && text.trim().length<20)throw Error(`Page ${number} is scanned and needs OCR. Enable it in Conversion settings.`);
          if(ocr) {
            progress({stage:`Reading scan ${number} of ${count}`,value:index/count*.9,page:number});
            const {pix,scale}=render(mupdf,page,bounds,300);
            let result;try{result=await ocr(new Uint8Array(pix.asPNG()),{psm:3,blocks:true});}finally{pix.destroy();}
            data.lines=ocrLines(result,scale,bounds);recognized=true;report.ocrPages.push(number);
            if(result.confidence<80)report.issues.push({page:number,message:`OCR confidence is ${Math.round(result.confidence)}%. Compare this page with the original.`});
          }
        } else if(legacyOCR) {report.existingOCRPages.push(number);await repairInitials(mupdf,page,data,bounds,ocr,report,number);}
        if(scan && !recognized)data.lines=normalizeScanLines(data.lines);
        const images=[];
        const addImage=box=>{if(area(box)<100)return;const id=`p${number}-${images.length+1}`;images.push({id,box,data:png(mupdf,page,box,150)});};
        if(scan) {
          if(data.lines.map(textOf).join('').length<40){addImage(bounds);report.issues.push({page:number,message:'A mostly illustrated page was preserved as an image.'});}
          else for(const box of scanFigures(mupdf,page,bounds,[...data.lines,...(data.maskRegions||[])]))addImage(box);
        } else {
          // Render image regions as displayed, retaining rotation and masks.
          const boxes=[];for(const im of data.images)if(!boxes.some(b=>area(union(b,im.box))<=Math.max(area(b),area(im.box))*1.05))boxes.push(im.box);
          for(const box of vectorFigures(page,bounds,data.lines)){
            if(boxes.some(b=>intersects(b,box)))continue;
            boxes.push(box);
            // Labels within a vector diagram stay in its rendered image.
            // Body prose outside that region remains reflowable.
            data.lines=data.lines.filter(l=>!(l.box[0]>=box[0]-1&&l.box[1]>=box[1]-1&&l.box[2]<=box[2]+1&&l.box[3]<=box[3]+1));
            report.issues.push({page:number,message:'A vector figure or table was preserved as an image. Check its labels and nearby reading order.'});
          }
          for(const box of boxes)addImage(box);
        }
        if(data.lines.some(l=>/\uFFFD|\u0000/.test(textOf(l))))report.issues.push({page:number,message:'Some embedded characters could not be decoded. Try OCR for all pages.'});
        if(data.lines.length && data.lines.some(l=>l.direction && Math.abs(l.direction[1])>.2))report.issues.push({page:number,message:'Rotated text needs a reading-order check.'});
        if(!data.lines.length&&!images.length)report.issues.push({page:number,message:'No readable content was found on this page; check whether it is blank.'});
        // Normalize nonzero crop-box origins for page layout inference.
        for(const l of data.lines)l.box=[l.box[0]-bounds[0],l.box[1]-bounds[1],l.box[2]-bounds[0],l.box[3]-bounds[1]];
        for(const im of images)im.box=[im.box[0]-bounds[0],im.box[1]-bounds[1],im.box[2]-bounds[0],im.box[3]-bounds[1]];
        const extracted={number,width,height,lines:data.lines,images:images.sort((a,b)=>a.box[1]-b.box[1]),ocr:recognized,legacyOCR:legacyOCR&&!recognized,scan};
        pages.push(extracted);hooks.page?.(extracted);
      }finally{page.destroy();mupdf.emptyStore();}
    }
    progress({stage:'Building chapters and table of contents',value:.93});
    const book=assembleBook(pages,outline,metadata,report);
    report.words=pages.reduce((n,p)=>n+p.lines.map(textOf).join(' ').split(/\s+/).filter(Boolean).length,0);
    report.notes=['Compare chapter openings, illustrations and reading order with the PDF. Browser layout reconstruction differs from the desktop edition.', 'Scans can contain undetected OCR errors. Tables, equations, footnotes, decorative lettering and illustrations inside scans may need manual editing.'];
    if(report.existingOCRPages.length)report.notes.push('Existing OCR was retained where usable. Select “Re-read every page” if the hidden text layer is inaccurate.');
    return {book,report};
  }finally{document.destroy();mupdf.emptyStore();}
}
