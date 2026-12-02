const $ = id => document.getElementById(id);
const token = document.querySelector('meta[name="reflow-token"]').content;
let chosenFile = null, activeJob = null, timer = null;
const sections = ['convert-form', 'progress-section', 'result-section', 'failure-section'];
function show(id) { sections.forEach(name => { $(name).hidden = name !== id; }); }
function error(message) { $('form-error').textContent = message; $('form-error').hidden = false; }
function choose(file) {
  if (!file) return;
  chosenFile = null; $('convert-button').disabled = true;
  if (!file.name.toLowerCase().endsWith('.pdf')) { error('Please choose a PDF file.'); return; }
  if (file.size > 150 * 1024 * 1024) { error('This PDF is too large. Choose a file smaller than 150 MB.'); return; }
  chosenFile = file;
  $('file-label').textContent = file.name;
  $('file-detail').textContent = `${(file.size / 1024 / 1024).toFixed(1)} MB · Ready to convert`;
  $('drop-zone').classList.add('has-file');
  $('convert-button').disabled = false;
  $('form-error').hidden = true;
}
$('pdf-file').addEventListener('change', event => choose(event.target.files[0]));
['dragenter', 'dragover'].forEach(type => $('drop-zone').addEventListener(type, event => { event.preventDefault(); $('drop-zone').classList.add('dragover'); }));
['dragleave', 'drop'].forEach(type => $('drop-zone').addEventListener(type, event => { event.preventDefault(); $('drop-zone').classList.remove('dragover'); }));
$('drop-zone').addEventListener('drop', event => choose(event.dataTransfer.files[0]));
async function api(path, options = {}) {
  const response = await fetch(path, { ...options, headers: { 'X-Reflow-Token': token, ...options.headers } });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Something went wrong. Please try again.');
  return data;
}
function fileURL(name) { return `/api/jobs/${activeJob}/files/${name}?token=${encodeURIComponent(token)}`; }
function failure(message) {
  clearTimeout(timer);
  show('failure-section');
  $('failure-message').textContent = message;
  $('log-link').href = fileURL('conversion.log');
}
function finished(job) {
  show('result-section');
  $('result-name').textContent = job.report.title || job.name;
  $('result-stats').replaceChildren();
  [[job.report.pages, 'source pages'], [job.report.output.toc.length, 'TOC entries'], [job.report.output.images, 'images']].forEach(([count, label]) => {
    const stat = document.createElement('div'); stat.className = 'stat';
    const strong = document.createElement('strong'); strong.textContent = count;
    const span = document.createElement('span'); span.textContent = label;
    stat.append(strong, span); $('result-stats').append(stat);
  });
  $('download-link').href = fileURL('book.epub');
  $('report-link').href = fileURL('report.json');
  $('markdown-link').href = fileURL('content.md');
  const notes = [];
  if (job.report.epubcheck.status === 'passed') notes.push('EPUB format validation passed.');
  else notes.push('Book structure and internal links checked.');
  const warnings = job.report.warnings.filter(s => !s.startsWith('Review chapter'));
  if (warnings.length) notes.push(...warnings.slice(0, 3));
  else notes.push('Take a quick look at the preview before you start reading.');
  $('quality-note').textContent = notes.join(' ');
}
async function poll() {
  try {
    const job = await api(`/api/jobs/${activeJob}`);
    if (job.status === 'done') { finished(job); return; }
    if (job.status === 'failed') { failure(job.error); return; }
    if (job.status === 'cancelled') { show('convert-form'); return; }
    $('progress-stage').textContent = job.stage;
    $('progress-fill').style.width = `${job.progress}%`;
    document.querySelector('.progress-track').setAttribute('aria-valuenow', job.progress);
    timer = setTimeout(poll, 1000);
  } catch (err) { failure('The connection to Reflow was interrupted. Keep the launcher open and reload this page.'); }
}
$('convert-form').addEventListener('submit', async event => {
  event.preventDefault();
  if (!chosenFile) return;
  $('convert-button').disabled = true;
  $('form-error').hidden = true;
  const form = new FormData($('convert-form')); form.set('file', chosenFile);
  try {
    const job = await api('/api/jobs', { method: 'POST', body: form });
    activeJob = job.id;
    show('progress-section');
    $('progress-file').textContent = chosenFile.name;
    $('progress-stage').textContent = 'Reading your PDF';
    $('progress-fill').style.width = '8%';
    poll();
  } catch (err) { error(err.message); }
  finally { $('convert-button').disabled = false; }
});
$('cancel-button').addEventListener('click', async () => { try { await api(`/api/jobs/${activeJob}/cancel`, { method: 'POST' }); clearTimeout(timer); show('convert-form'); } catch (err) { failure(err.message); } });
function reset() {
  chosenFile = null; activeJob = null;
  $('convert-form').reset(); $('convert-button').disabled = true;
  $('file-label').textContent = 'Drop your PDF here'; $('file-detail').textContent = 'or choose a file from your computer';
  $('drop-zone').classList.remove('has-file'); show('convert-form'); $('pdf-file').focus();
}
$('another-button').addEventListener('click', reset);
$('delete-button').addEventListener('click', async () => {
  try { await api(`/api/jobs/${activeJob}`, { method: 'DELETE' }); reset(); }
  catch (err) { $('quality-note').textContent = err.message; }
});
$('retry-button').addEventListener('click', () => { show('convert-form'); });
$('preview-button').addEventListener('click', () => { $('book-preview').src = fileURL('preview.html'); $('preview-dialog').showModal(); });
$('close-preview').addEventListener('click', () => $('preview-dialog').close());
