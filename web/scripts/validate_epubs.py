"""Validate only generated test artifacts, using the existing pinned validator."""
import os
from pathlib import Path
import subprocess
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.bootstrap import validator
validator()
jar = os.environ.get('EPUBCHECK_JAR')
if not jar:
    raise SystemExit('EPUBCheck is required for the browser release checks')
books = sorted((ROOT / '.build/browser-tests').glob('*.epub'))
if not books:
    raise SystemExit('No generated EPUBs to validate')
for book in books:
    print(book.name, flush=True)
    subprocess.run(['java', '-jar', jar, str(book), '--failonwarnings'], check=True)
