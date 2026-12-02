"""A loopback-only, private browser interface. PDF work runs in child processes."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import uuid
import webbrowser

from flask import Flask, abort, jsonify, request, send_file
from werkzeug.exceptions import HTTPException


def stop_process(process):
    if process.poll() is not None:
        return
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGTERM)
        else:
            process.terminate()
    except ProcessLookupError:
        pass


def create_app(data_dir=None, *, start_workers=True):
    app = Flask(__name__, static_folder="static", static_url_path="/static")
    app.config["MAX_CONTENT_LENGTH"] = 150 * 1024 * 1024
    root = Path(data_dir or os.environ.get("REFLOW_DATA_DIR", Path.home() / ".reflow")).resolve()
    root.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(32)
    jobs, lock = {}, threading.RLock()
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="reflow")
    app.extensions["reflow"] = {"jobs": jobs, "lock": lock, "token": token, "root": root, "executor": executor}

    @app.before_request
    def private_local_app():
        host = request.host.split(":")[0]
        if host not in ("127.0.0.1", "localhost", "[::1]", "::1"):
            abort(403)
        if request.path.startswith("/api/"):
            supplied = request.headers.get("X-Reflow-Token", "") or request.args.get("token", "")
            if not secrets.compare_digest(supplied, token):
                abort(403)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("Origin")
            if origin and origin != request.host_url.rstrip("/"):
                abort(403)

    @app.after_request
    def headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; frame-src 'self'; connect-src 'self'; object-src 'none'; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'self'")
        if request.path.endswith("/preview.html"):
            response.headers["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src data:; style-src 'unsafe-inline'"
        return response

    @app.errorhandler(HTTPException)
    def http_error(error):
        message = "This PDF is too large. The limit is 150 MB." if error.code == 413 else error.description
        return jsonify(error=message), error.code

    @app.get("/")
    def index():
        return (Path(__file__).parent / "static/index.html").read_text(encoding="utf-8").replace("__SESSION_TOKEN__", token)

    @app.get("/health")
    def health():
        return jsonify(app="reflow", ready=True)

    def public(job):
        return {key: value for key, value in job.items() if key not in ("path", "process", "future")}

    def worker(job_id, options):
        with lock:
            job = jobs[job_id]
            if job["status"] == "cancelled":
                return
            job.update(status="running", progress=8, stage="Reading your PDF")
        folder = job["path"]
        command = [sys.executable, "-m", "pdf_to_epub.cli", str(folder / "source.pdf"), "--out", str(folder / "result"),
                   "--language", options["language"], "--chapter-level", options["chapter_level"],
                   "--fallback-title", Path(job["name"]).stem]
        for key in ("title", "author"):
            if options[key]:
                command.extend([f"--{key}", options[key]])
        if options.get("ocr") == "off":
            command.extend(["--ocr", "off"])
        validator = os.environ.get("EPUBCHECK_JAR")
        if validator and Path(validator).is_file():
            command.extend(["--epubcheck", validator])
        try:
            with (folder / "conversion.log").open("w", encoding="utf-8") as log:
                process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                           encoding="utf-8", bufsize=1, start_new_session=True,
                                           env={**os.environ, "PYTHONUTF8": "1"})
                with lock:
                    job["process"] = process
                    if job["status"] == "cancelled":
                        stop_process(process)
                for line in process.stdout:
                    log.write(line)
                    log.flush()
                    with lock:
                        if "Extracting" in line:
                            job.update(progress=25, stage="Rebuilding text, chapters and images")
                        if "OCR" in line:
                            job.update(progress=35, stage="Reading scanned pages")
                        if "Building" in line:
                            job.update(progress=75, stage="Creating your EPUB")
                        if "Validating" in line:
                            job.update(progress=90, stage="Checking the finished book")
                exit_code = process.wait()
            with lock:
                job.pop("process", None)
                if job["status"] == "cancelled":
                    return
                if exit_code != 0:
                    lines = (folder / "conversion.log").read_text(encoding="utf-8", errors="replace").splitlines()
                    detail = next((s.partition("Conversion failed:")[2].strip() for s in reversed(lines)
                                   if "Conversion failed:" in s), "The PDF could not be converted. See the conversion log for details.")
                    job.update(status="failed", stage="Conversion needs attention", error=detail.replace(str(folder), "conversion folder"))
                else:
                    report = json.loads((folder / "result/report.json").read_text(encoding="utf-8"))
                    job.update(status="done", progress=100, stage="Your EPUB is ready", report=report)
                job["elapsed_seconds"] = round(time.time() - job["created_at"], 1)
        except Exception:
            with lock:
                job.update(status="failed", error="Conversion could not finish. Check the log and try another PDF.")

    @app.post("/api/jobs")
    def upload():
        upload_file = request.files.get("file")
        if not upload_file or not upload_file.filename:
            return jsonify(error="Choose a PDF first."), 400
        if upload_file.stream.read(5) != b"%PDF-":
            return jsonify(error="This file does not look like a PDF."), 400
        upload_file.stream.seek(0)
        language = request.form.get("language", "en")
        if language not in ("en", "nb", "de", "fr", "es", "it", "pt", "nl", "sv", "da"):
            return jsonify(error="Choose a supported language."), 400
        chapter_level = request.form.get("chapter_level", "1")
        if chapter_level not in ("1", "2", "3"):
            return jsonify(error="Invalid chapter setting."), 400
        with lock:
            if sum(job["status"] in ("queued", "running") for job in jobs.values()) >= 5:
                return jsonify(error="The queue is full. Let a conversion finish first."), 429
            job_id = uuid.uuid4().hex
            folder = root / job_id
            folder.mkdir()
            upload_file.save(folder / "source.pdf")
            filename = Path(upload_file.filename.replace("\\", "/")).name[:180]
            job = {"id": job_id, "name": filename, "path": folder, "status": "queued", "progress": 0,
                   "stage": "Waiting to start", "created_at": time.time()}
            jobs[job_id] = job
            options = {"title": request.form.get("title", "").strip()[:300],
                       "author": request.form.get("author", "").strip()[:300],
                       "language": language, "chapter_level": chapter_level,
                       "ocr": request.form.get("ocr", "auto")}
            if start_workers:
                job["future"] = executor.submit(worker, job_id, options)
            return jsonify(public(job)), 202

    @app.get("/api/jobs/<job_id>")
    def status(job_id):
        with lock:
            if job_id not in jobs:
                abort(404)
            return jsonify(public(jobs[job_id]))

    @app.post("/api/jobs/<job_id>/cancel")
    def cancel(job_id):
        with lock:
            job = jobs.get(job_id)
            if not job:
                abort(404)
            if job["status"] in ("queued", "running"):
                job["status"] = "cancelled"
                if job.get("process"):
                    stop_process(job["process"])
            return jsonify(public(job))

    @app.delete("/api/jobs/<job_id>")
    def remove(job_id):
        with lock:
            job = jobs.get(job_id)
            if not job:
                abort(404)
            if job["status"] in ("queued", "running") or job.get("process"):
                return jsonify(error="Wait for the conversion to stop first."), 409
            shutil.rmtree(job["path"])
            del jobs[job_id]
            return jsonify(deleted=True)

    @app.get("/api/jobs/<job_id>/files/<name>")
    def download(job_id, name):
        with lock:
            job = jobs.get(job_id)
            if not job:
                abort(404)
            if name == "conversion.log":
                path = job["path"] / name
            elif name in ("book.epub", "preview.html", "report.json", "content.md", "source.pdf"):
                path = job["path"] / "source.pdf" if name == "source.pdf" else job["path"] / "result" / name
            else:
                abort(404)
            if not path.is_file():
                abort(404)
            filename = (Path(job["name"]).stem + ".epub") if name == "book.epub" else name
            return send_file(path, as_attachment=name not in ("preview.html", "source.pdf"), download_name=filename)

    return app


def main():
    from waitress import serve
    parser = argparse.ArgumentParser(description="Open Reflow, your local PDF to EPUB app")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--data-dir", type=Path)
    args = parser.parse_args()
    port = args.port
    if port == 0:
        with socket.socket() as connection:
            connection.bind(("127.0.0.1", 0))
            port = connection.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    app = create_app(args.data_dir)
    print(f"Reflow is ready at {url}", flush=True)
    print("Your PDFs stay on this computer. Close this window to stop the app.", flush=True)
    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        serve(app, host="127.0.0.1", port=port, threads=4)
    finally:
        state = app.extensions["reflow"]
        with state["lock"]:
            for job in state["jobs"].values():
                if job.get("process"):
                    stop_process(job["process"])
        state["executor"].shutdown(wait=False, cancel_futures=True)


if __name__ == "__main__":
    main()
