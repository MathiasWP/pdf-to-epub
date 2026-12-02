"""Reproducible local corpus run. Books and conversion outputs stay untracked."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import hashlib
import os
from pathlib import Path
import posixpath
import re
import subprocess
import sys
import time
import unicodedata
from urllib.parse import unquote
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from bs4 import BeautifulSoup
from pdf_to_epub.inspect_epub import inspect_epub

ROOT = Path(__file__).resolve().parents[1]
CASES = [
    ("progit-chapter1", "progit-chapter1.pdf", None),
    ("thinkpython-chapters", "thinkpython2-chapters1-2.pdf", None),
    ("byte-basics", "byte-of-python-basics.pdf", None),
    ("docling-paper", "docling-2408.09869v5.pdf", None),
    ("bert-paper", "bert-N19-1423.pdf", None),
    ("scan", "thinkpython2-simulated-scan.pdf", None),
    ("alice", "alice-mestremateo.pdf", "alice-mestremateo.epub"),
    ("byte-full", "byte-of-python.pdf", "byte-of-python.epub"),
    ("progit-full", "progit-2.1.450.pdf", "progit-2.1.450.epub"),
    ("thinkpython-full", "thinkpython2-2.4.1.pdf", None),
    ("alice-illustrated", "alice-adobe.pdf", None),
]


def epub_text(path):
    with ZipFile(path) as z:
        container = ET.fromstring(z.read("META-INF/container.xml"))
        opf_path = next(e.attrib["full-path"] for e in container.iter() if "full-path" in e.attrib)
        opf = ET.fromstring(z.read(opf_path))
        items = {el.attrib["id"]: el.attrib for el in opf.iter() if el.tag.endswith("}item")}
        parts = []
        for ref in opf.iter():
            if not ref.tag.endswith("}itemref"):
                continue
            item = items[ref.attrib["idref"]]
            if "nav" in item.get("properties", ""):
                continue
            name = posixpath.normpath(posixpath.join(posixpath.dirname(opf_path), unquote(item["href"])))
            soup = BeautifulSoup(z.read(name), "html.parser")
            for el in soup.select("script,style,nav"):
                el.decompose()
            parts.append((soup.body or soup).get_text(" ", strip=True))
        return "\n".join(parts)


def tokens(text):
    text = unicodedata.normalize("NFKC", text).casefold().replace("\u00ad", "")
    return re.findall(r"[^\W_]+", text)


def compare(reference, converted):
    left, right = tokens(reference), tokens(converted)
    a, b = Counter(left), Counter(right)
    shared = sum((a & b).values())
    precision, recall = shared / max(1, len(right)), shared / max(1, len(left))
    a5, b5 = Counter(zip(*(left[i:] for i in range(5)))), Counter(zip(*(right[i:] for i in range(5))))
    return {"reference_words": len(left), "output_words": len(right),
            "token_recall": round(recall, 4), "token_precision": round(precision, 4),
            "token_f1": round(2 * precision * recall / max(.00001, precision + recall), 4),
            "five_word_sequence_recall": round(sum((a5 & b5).values()) / max(1, sum(a5.values())), 4)}


def structure_checks(case, path):
    """Corpus-specific acceptance criteria catch losses that token overlap misses."""
    info = inspect_epub(path)
    failures = []
    with ZipFile(path) as archive:
        code_blocks = sum(len(ET.fromstring(archive.read(name)).findall('.//{http://www.w3.org/1999/xhtml}pre'))
                          for name in archive.namelist() if name.endswith('.xhtml'))
    if case == 'progit-full':
        required = ['Getting Started', 'Git Basics', 'Git Branching', 'Git on the Server',
                    'Distributed Git', 'GitHub', 'Git Tools', 'Customizing Git',
                    'Git and Other Systems', 'Git Internals',
                    'Appendix A: Git in Other Environments',
                    'Appendix B: Embedding Git in your Applications',
                    'Appendix C: Git Commands', 'Index']
        actual = {' '.join(title.casefold().split()) for title in info['toc']}
        failures.extend(f'Missing chapter in navigation: {title}' for title in required
                        if ' '.join(title.casefold().split()) not in actual)
        if code_blocks < 30:
            failures.append('Programming examples were not preserved as code blocks')
    if case in ('alice', 'alice-illustrated'):
        chapters = {m[1].upper() for title in info['toc']
                    if (m := re.match(r'chapter\s+([ivxlcdm]+)\b', title, re.I))}
        expected = {'I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X', 'XI', 'XII'}
        if chapters != expected:
            failures.append(f'Chapter navigation mismatch: {sorted(chapters)}')
    return {'status': 'failed' if failures else 'passed', 'errors': failures, 'code_blocks': code_blocks}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", default=datetime.now().strftime("run-%Y%m%d-%H%M%S"))
    parser.add_argument("--cases", nargs="*")
    args = parser.parse_args()
    run = ROOT / "benchmarks/runs" / args.name
    run.mkdir(parents=True, exist_ok=False)
    summary = {"created_utc": datetime.now(timezone.utc).isoformat(), "cases": [],
               "extractor_sha256": hashlib.sha256((ROOT / "src/pdf_to_epub/extract.py").read_bytes()).hexdigest(),
               "note": "Token overlap and local five-word sequences are diagnostics, not a percentage quality guarantee. Full reading order, typography and semantic correctness require review."}
    for case, filename, reference in CASES:
        if args.cases and case not in args.cases:
            continue
        output = run / case
        start = time.monotonic()
        jar = Path(os.environ.get("EPUBCHECK_JAR", ROOT / "vendor/epubcheck-5.2.1/epubcheck.jar"))
        if not jar.is_file():
            jar = Path.home() / ".cache/reflow/epubcheck-5.2.1/epubcheck.jar"
        command = [sys.executable, "-m", "pdf_to_epub.cli", str(ROOT / "benchmarks/downloads" / filename),
                   "--out", str(output)]
        if jar.is_file():
            command.extend(["--epubcheck", str(jar)])
        with (run / f"{case}.log").open("w") as log:
            result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT)
        row = {"id": case, "source": filename, "exit_code": result.returncode,
               "seconds": round(time.monotonic() - start, 2)}
        if (output / "report.json").is_file():
            report = json.loads((output / "report.json").read_text())
            row.update(pages=report["pages"], source_token_coverage=report["source_token_coverage"],
                       body_token_coverage=report.get("body_token_coverage"),
                       images=report["output"]["images"], toc_entries=len(report["output"]["toc"]),
                       epubcheck=report["epubcheck"]["status"],
                       removed_margin_items=len(report.get("extraction", {}).get("removed_margin_items", [])),
                       recovered_graphics=len(report.get("extraction", {}).get("recovered_graphics", [])))
            if reference and result.returncode == 0:
                row["reference_epub"] = reference
                row["comparison"] = compare(epub_text(ROOT / "benchmarks/downloads" / reference), epub_text(output / "book.epub"))
            if result.returncode == 0:
                row['structure_checks'] = structure_checks(case, output / 'book.epub')
                if row['structure_checks']['errors']:
                    row['exit_code'] = 1
        if result.returncode:
            row["error"] = (run / f"{case}.log").read_text(errors="replace")[-1600:]
        summary["cases"].append(row)
        (run / "summary.json").write_text(json.dumps(summary, indent=2))
        print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
