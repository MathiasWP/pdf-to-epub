"""One entry point for a source checkout: install once, validate, open the app."""
import hashlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request
import venv
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
EPUBCHECK_VERSION = '5.2.1'
EPUBCHECK_SHA256 = '0532f6291faa2bb729dd253f958868a2a57dbd2c32f881a97c7c980c5940309e'


def validator():
    if os.environ.get('EPUBCHECK_JAR'):
        return
    bundled = ROOT / f'vendor/epubcheck-{EPUBCHECK_VERSION}/epubcheck.jar'
    cache = Path(os.environ.get('REFLOW_CACHE_DIR', Path.home() / '.cache/reflow'))
    jar = cache / f'epubcheck-{EPUBCHECK_VERSION}/epubcheck.jar'
    try:
        subprocess.run(['java', '-version'], check=True, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=15)
        if bundled.is_file():
            jar = bundled
        elif not jar.is_file():
            print('Installing the EPUB format checker (one download, 31 MB)…', flush=True)
            url = f'https://github.com/w3c/epubcheck/releases/download/v{EPUBCHECK_VERSION}/epubcheck-{EPUBCHECK_VERSION}.zip'
            with urllib.request.urlopen(url, timeout=60) as response:
                data = response.read(50 * 1024 * 1024)
            if hashlib.sha256(data).hexdigest() != EPUBCHECK_SHA256:
                raise ValueError('EPUBCheck download checksum did not match')
            cache.mkdir(parents=True, exist_ok=True)
            with ZipFile(io.BytesIO(data)) as archive:
                for member in archive.infolist():
                    target = (cache / member.filename).resolve()
                    if not target.is_relative_to(cache.resolve()):
                        raise ValueError('Unexpected path in EPUBCheck archive')
                archive.extractall(cache)
        os.environ['EPUBCHECK_JAR'] = str(jar)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f'EPUBCheck is unavailable ({error}). Built-in book checks are still enabled.', flush=True)
        print('Install Java 8 or newer to enable full EPUB format validation.', flush=True)


def main():
    if not (3, 11) <= sys.version_info[:2] < (3, 14):
        raise SystemExit('Reflow needs Python 3.11, 3.12 or 3.13. Download Python 3.13 from python.org.')
    environment = ROOT / '.venv'
    python = environment / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    if not python.is_file():
        print('Setting up Reflow for the first time…', flush=True)
        venv.EnvBuilder(with_pip=True).create(environment)
    stamp = environment / '.reflow-installed'
    digest = hashlib.sha256((ROOT / 'pyproject.toml').read_bytes()).hexdigest()
    if not stamp.is_file() or stamp.read_text() != digest:
        print('Installing the reading engine. First setup can take a few minutes…', flush=True)
        # Recent pip correctly identifies current macOS wheels, including Intel Macs.
        subprocess.run([str(python), '-m', 'pip', 'install', '--upgrade', 'pip'], check=True)
        subprocess.run([str(python), '-m', 'pip', 'install', '-e', str(ROOT)], check=True)
        stamp.write_text(digest)
    validator()
    os.chdir(ROOT)
    os.execv(str(python), [str(python), '-m', 'pdf_to_epub.web', *sys.argv[1:]])


if __name__ == '__main__':
    try:
        main()
    except (OSError, subprocess.SubprocessError) as error:
        print(f'\nReflow could not start: {error}\nCheck your internet connection and try again.', file=sys.stderr)
        input('Press Enter to close…')
        raise SystemExit(1)
