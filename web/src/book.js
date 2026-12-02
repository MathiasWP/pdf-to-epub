// Structured book model shared by browser conversion and regression tests.
export const escapeXML = value => String(value ?? '').normalize('NFC').replace(/[\x00-\x08\x0B\x0C\x0E-\x1F\uFFFE\uFFFF]/g, '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&apos;');
export const median = values => { const a = [...values].sort((a,b)=>a-b); return a.length ? a[Math.floor(a.length/2)] : 12; };
export const key = s => s.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
export const area = r => Math.max(0,r[2]-r[0])*Math.max(0,r[3]-r[1]);
export const union = (a,b) => [Math.min(a[0],b[0]),Math.min(a[1],b[1]),Math.max(a[2],b[2]),Math.max(a[3],b[3])];
export const intersects = (a,b) => a[0]<b[2] && a[2]>b[0] && a[1]<b[3] && a[3]>b[1];
export const textOf = line => line.runs.map(r=>r.text).join('');
export function lineHTML(line) {
  return line.runs.map(r => {
    let text = escapeXML(r.text.replace(/\u00ad/g, ''));
    if (r.italic) text = `<em>${text}</em>`;
    if (r.bold) text = `<strong>${text}</strong>`;
    return text;
  }).join('').trim();
}
function bodySize(lines) {
  const sizes = new Map();
  for (const l of lines) for (const r of l.runs) { const s = Math.round(r.size*2)/2; sizes.set(s,(sizes.get(s)||0)+r.text.length); }
  return [...sizes].sort((a,b)=>b[1]-a[1])[0]?.[0] || 12;
}
function joinHTML(a,b) {
  // Do not guess whether a printed hyphen belongs to a compound word.
  // Soft hyphens are explicitly discretionary; hard hyphens stay visible.
  return /[-\u2010](?:<\/\w+>)*$/.test(a) ? a+b : a+' '+b;
}
function orderLines(lines, width) {
  // A continuous gutter is strong evidence of two columns. Spanning headings
  // divide the page into bands so their position does not swap the columns.
  const left=lines.filter(l=>l.box[2]<width*.53 && l.box[0]<width*.35);
  const right=lines.filter(l=>l.box[0]>width*.45);
  if (left.length<5 || right.length<5) return [...lines].sort((a,b)=>a.box[1]-b.box[1] || a.box[0]-b.box[0]);
  const gutter=(Math.max(...left.map(l=>l.box[2]))+Math.min(...right.map(l=>l.box[0])))/2;
  const spans=lines.filter(l=>l.box[0]<gutter && l.box[2]>gutter).sort((a,b)=>a.box[1]-b.box[1]);
  const result=[]; let y=-Infinity;
  for(const span of [...spans,{box:[0,Infinity,0,Infinity],sentinel:true}]) {
    const band=lines.filter(l=>l.box[1]>=y && l.box[1]<span.box[1] && !spans.includes(l));
    for(const isLeft of [true,false]) result.push(...band.filter(l=>(l.box[0]<gutter)===isLeft).sort((a,b)=>a.box[1]-b.box[1]));
    if(!span.sentinel) result.push(span);
    y=span.box[1];
  }
  return result;
}
export function assembleBook(pages, outline, metadata, report) {
  const repeats=new Map();
  for(const p of pages) for(const l of p.lines) {
    const t=textOf(l).trim();
    if(t.length<100 && (l.box[3]<p.height*.12 || l.box[1]>p.height*.89)) {
      const sig=key(t).replace(/\d+/g,'#');
      if(!repeats.has(sig)) repeats.set(sig,new Set()); repeats.get(sig).add(p.number);
    }
  }
  const globalSize=bodySize(pages.flatMap(p=>p.lines));
  const sections=[]; let section;
  const start=(title,page)=>{ section={title,page,blocks:[]};sections.push(section); };
  let previousLine=null, lastPage=0,lastHeading=null;
  report.removedMargins=[];
  for(const p of pages) {
    const size=(p.ocr||p.scan)?median(p.lines.filter(l=>textOf(l).length>30&&!l.dropcap).map(l=>l.box[3]-l.box[1])):globalSize;
    // Visible large initials already have a correct Unicode character. Attach
    // them geometrically to the opening word rather than making a chapter.
    for(const l of [...p.lines]){
      if(!/^[\p{Lu}]$/u.test(textOf(l).trim())||Math.max(...l.runs.map(r=>r.size))<size*1.7)continue;
      const target=p.lines.filter(t=>t!==l && t.box[0]>=l.box[2]-size*.3 && t.box[0]<l.box[2]+size*3 && t.box[1]>=l.box[1]-size && t.box[1]<l.box[3]-size*.5 && /^[\p{Ll}]/u.test(textOf(t))).sort((a,b)=>a.box[1]-b.box[1])[0];
      if(target){target.runs[0].text=textOf(l).trim()+target.runs[0].text;p.lines=p.lines.filter(t=>t!==l);}
    }
    const filtered=p.lines.filter(l=>{
      const t=textOf(l).trim(), sig=key(t).replace(/\d+/g,'#');
      const marginal=l.box[3]<p.height*.12 || l.box[1]>p.height*.89;
      const large=(p.scan?l.box[3]-l.box[1]:Math.max(...l.runs.map(r=>r.size)))>size*1.25;
      if(marginal && !large && ((repeats.get(sig)?.size||0)>=3 || /^\d{1,4}$/.test(t))) {
        report.removedMargins.push({page:p.number,text:t});return false;
      }
      return !!t;
    });
    const lines=orderLines(filtered,p.width);
    const left=lines.length?Math.min(...lines.filter(l=>textOf(l).length>30).map(l=>l.box[0])):0;
    const spacings=lines.slice(1).map((l,i)=>l.box[1]-lines[i].box[1]).filter(d=>d>size*.7&&d<size*2.2);
    const leading=median(spacings.length?spacings:[size*1.3]);
    const marks=outline.filter(o=>o.page===p.number);
    if(marks.length && !section?.blocks.length)start(marks[0].title,p.number);
    else if(marks.length && section?.page!==p.number) {start(marks[0].title,p.number);previousLine=null;lastHeading=null;}
    const opening=lines.find(l=>textOf(l).trim().length>25);
    if(!outline.length && p.scan && p.number>1 && opening?.box[1]>p.height*.32 && lines.reduce((n,l)=>n+textOf(l).length,0)>200 && !p.images.some(im=>im.box[3]<opening.box[1]&&area(im.box)>p.width*p.height*.1)){
      const marker=lines.slice(0,5).find(l=>/^(?:[IVXLCDM]{1,8}|\d{1,3})$/.test(textOf(l).trim())&&l.box[3]<opening.box[1]-size*2);
      start(marker?textOf(marker).trim():`Page ${p.number}`,p.number);previousLine=null;lastHeading=null;
      if(!marker)report.issues.push({page:p.number,message:'A large opening gap suggests a new section, but no chapter title was readable. The table of contents uses its PDF page number.'});
    }
    const images=[...p.images];
    const addImage=im=>{if(!section)start('Opening pages',p.number);section.blocks.push({type:'image',image:im.id,page:p.number});previousLine=null;};
    for(let i=0;i<lines.length;i++) {
      const l=lines[i], t=textOf(l).trim();
      while(images.length && images[0].box[3]<=l.box[1]+size) addImage(images.shift());
      const mark=marks.find(m=>key(m.title)===key(t) || (key(t).length>8 && key(m.title).includes(key(t))));
      const maxSize=l.dropcap?size:p.scan?l.box[3]-l.box[1]:Math.max(...l.runs.map(r=>r.size));
      const chapter=/^(?:chapter|part|book)\s+(?:\d+|[ivxlcdm]+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b/i.test(t) && t.length<130;
      const numbered=/^(?:[IVXLCDM]{1,8}|\d{1,3})$/.test(t) && i<3 && l.box[1]>p.height*.14 && l.box[1]<p.height*.55 && lines[i+1]?.box[1]-l.box[3]>size*2;
      const numberedTitle=/^\d+(?:\.\d+)*\s+\p{Lu}/u.test(t) && t.length<100 && l.runs.some(r=>r.bold);
      const heading=(mark || chapter || numbered || (!p.legacyOCR && (numberedTitle || (t.length>1 && t.length<120 && /[\p{L}\p{N}]/u.test(t) && maxSize>size*1.35 && !/[,;]$/.test(t)))));
      if(heading) {
        if(outline.length && !mark){
          if(!section)start(metadata.title,p.number);
          section.blocks.push({type:'subheading',html:lineHTML(l),page:p.number});
        }else if(!mark && lastHeading && section?.blocks.length===1 && lastHeading.page===p.number && l.box[1]-lastHeading.y<maxSize*3){
          section.title+=' '+t;section.blocks[0].html+=' '+lineHTML(l);
        }else{
          if(!section || section.blocks.length)start(mark?.title||t,p.number);
          section.blocks.push({type:'heading',html:lineHTML(l),page:p.number});
        }
        lastHeading={page:p.number,y:l.box[3]};previousLine=null;
        continue;
      }
      if(!section) start(marks[0]?.title||metadata.title||'Reading',p.number);
      const html=lineHTML(l);
      const prev=section.blocks.at(-1);
      const isList=/^(?:[•●▪‣]|\d+[.)])\s/.test(t);
      const mono=l.runs.length && l.runs.every(r=>r.mono) && !p.scan;
      const type=mono?'code':isList?'list':'paragraph';
      const newPage=lastPage!==p.number;
      const gap=previousLine?l.box[1]-previousLine.box[1]:Infinity;
      const indent=l.box[0]>left+size*.7 && previousLine && previousLine.box[0]<=left+size*.4;
      const prevText=previousLine?textOf(previousLine).trim():'';
      const continuation=prev?.type===type && type==='paragraph' && previousLine && !isList && !indent &&
        (newPage ? /[\p{Ll},;\-]$/u.test(prevText) && /^[\p{Ll}]/u.test(t) : gap>size*.5 && gap<leading*1.45);
      if(continuation) prev.html=prevText.endsWith('\u00ad')?prev.html+html:joinHTML(prev.html,html);
      else if(type==='code' && prev?.type==='code' && !newPage && gap<leading*1.5) prev.html+='\n'+escapeXML(t);
      else section.blocks.push({type,html:mono?escapeXML(textOf(l)):html,page:p.number});
      previousLine=l;lastPage=p.number;
    }
    for(const im of images) addImage(im);
  }
  const book={...metadata,sections:sections.filter(s=>s.blocks.length),images:pages.flatMap(p=>p.images)};
  if(!book.sections.length) throw Error('No readable content was found. Try enabling OCR for scanned pages.');
  report.chapters=book.sections.length;report.images=book.images.length;
  return book;
}
export function blockHTML(block, imageURL=id=>`images/${id}.png`) {
  if(block.type==='image') return `<figure><img src="${escapeXML(imageURL(block.image))}" alt="Illustration from PDF page ${block.page}" /></figure>`;
  const tag={heading:'h1',subheading:'h2',paragraph:'p',code:'pre',list:'p'}[block.type]||'p';
  return `<${tag}>${block.html}</${tag}>`;
}
export const bookCSS='body{font-family:serif;line-height:1.55;margin:5%;overflow-wrap:break-word}h1{font-size:1.7em;line-height:1.2;break-after:avoid}p{margin:.65em 0}img{max-width:100%;height:auto}figure{margin:1.5em 0;text-align:center}pre{white-space:pre-wrap;font-size:.85em}nav ol{padding-left:1.4em}a{color:inherit}';
