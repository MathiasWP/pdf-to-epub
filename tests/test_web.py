import io
from pathlib import Path
import time
from zipfile import ZipFile

from pdf_to_epub.web import create_app

ROOT = Path(__file__).resolve().parents[1]


def test_local_upload_convert_preview_download_and_delete(tmp_path):
    app = create_app(tmp_path)
    state = app.extensions['reflow']
    client = app.test_client()
    headers = {'X-Reflow-Token': state['token']}
    try:
        with (ROOT / 'examples/sample.pdf').open('rb') as source:
            response = client.post('/api/jobs', data={'file': (source, 'My Book.pdf')}, headers=headers)
        assert response.status_code == 202
        job_id = response.json['id']
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            job = client.get(f'/api/jobs/{job_id}', headers=headers).json
            if job['status'] in ('done', 'failed'):
                break
            time.sleep(.1)
        assert job['status'] == 'done', job
        epub = client.get(f'/api/jobs/{job_id}/files/book.epub', headers=headers)
        assert epub.status_code == 200
        assert 'My Book.epub' in epub.headers['Content-Disposition']
        with ZipFile(io.BytesIO(epub.data)) as archive:
            assert archive.read('mimetype') == b'application/epub+zip'
        preview = client.get(f'/api/jobs/{job_id}/files/preview.html', headers=headers)
        assert 'sandbox' in preview.headers['Content-Security-Policy']
        assert b'blue lantern' in preview.data
        epub.close()
        preview.close()
        assert client.delete(f'/api/jobs/{job_id}', headers=headers).status_code == 200
        assert not (tmp_path / job_id).exists()
        assert client.get(f'/api/jobs/{job_id}', headers=headers).status_code == 404
    finally:
        state['executor'].shutdown(wait=True)


def test_rejects_foreign_origins_missing_tokens_and_non_pdf(tmp_path):
    app = create_app(tmp_path, start_workers=False)
    client = app.test_client()
    token = app.extensions['reflow']['token']
    headers = {'X-Reflow-Token': token}
    assert client.get('/api/jobs/anything').status_code == 403
    assert client.get('/', base_url='http://evil.example').status_code == 403
    assert client.post('/api/jobs', headers={**headers, 'Origin': 'https://evil.example'}).status_code == 403
    response = client.post('/api/jobs', data={'file': (io.BytesIO(b'not a PDF'), 'pretend.pdf')}, headers=headers)
    assert response.status_code == 400
    assert list(tmp_path.iterdir()) == []
    app.extensions['reflow']['executor'].shutdown()


def test_cancel_and_delete_queued_conversion(tmp_path):
    app = create_app(tmp_path, start_workers=False)
    client = app.test_client()
    headers = {'X-Reflow-Token': app.extensions['reflow']['token']}
    with (ROOT / 'examples/sample.pdf').open('rb') as source:
        job = client.post('/api/jobs', data={'file': (source, 'sample.pdf')}, headers=headers).json
    endpoint = f'/api/jobs/{job["id"]}'
    assert client.delete(endpoint, headers=headers).status_code == 409
    assert client.post(endpoint + '/cancel', headers=headers).json['status'] == 'cancelled'
    assert client.delete(endpoint, headers=headers).status_code == 200
    app.extensions['reflow']['executor'].shutdown()
