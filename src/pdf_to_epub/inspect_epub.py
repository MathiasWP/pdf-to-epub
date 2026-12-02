"""Small integrity checks and expected-content assertions; not an EPUBCheck replacement."""
import posixpath
import re
from collections import Counter
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET
from zipfile import ZIP_STORED, ZipFile

NS = {"c": "urn:oasis:names:tc:opendocument:xmlns:container",
      "o": "http://www.idpf.org/2007/opf", "h": "http://www.w3.org/1999/xhtml"}


def words(text):
    return re.findall(r"[^\W_]+", text.casefold(), re.UNICODE)


def normalize(text):
    return " ".join(text.split()).casefold()


def inspect_epub(path):
    errors = []
    with ZipFile(path) as archive:
        names = set(archive.namelist())
        first = archive.infolist()[0]
        if first.filename != "mimetype" or first.compress_type != ZIP_STORED:
            errors.append("mimetype must be the first, uncompressed entry")
        if archive.read("mimetype") != b"application/epub+zip":
            errors.append("Invalid mimetype")
        container = ET.fromstring(archive.read("META-INF/container.xml"))
        opf_path = container.find("c:rootfiles/c:rootfile", NS).attrib["full-path"]
        opf = ET.fromstring(archive.read(opf_path))
        base = posixpath.dirname(opf_path)
        manifest = {}
        nav_path = None
        image_count = 0
        for item in opf.findall("o:manifest/o:item", NS):
            target = posixpath.normpath(posixpath.join(base, unquote(item.attrib["href"])))
            manifest[item.attrib["id"]] = target
            if target not in names:
                errors.append(f"Missing manifest resource: {target}")
            if "nav" in item.attrib.get("properties", "").split():
                nav_path = target
            image_count += item.attrib["media-type"].startswith("image/")
        spine = []
        for ref in opf.findall("o:spine/o:itemref", NS):
            target = manifest.get(ref.attrib["idref"])
            if not target:
                errors.append("Unknown spine item")
            elif target in names:
                spine.append(target)
        trees = {name: ET.fromstring(archive.read(name)) for name in names
                 if name.endswith(".xhtml")}
        for name, tree in trees.items():
            for node in tree.iter():
                for attr in ("href", "src"):
                    link = node.attrib.get(attr)
                    if not link:
                        continue
                    parts = urlsplit(link)
                    if parts.scheme or parts.netloc:
                        continue
                    target = (posixpath.normpath(posixpath.join(posixpath.dirname(name),
                              unquote(parts.path))) if parts.path else name)
                    if target not in names:
                        errors.append(f"Broken resource link: {name} → {link}")
                    elif parts.fragment and target in trees:
                        ids = {el.attrib.get("id") for el in trees[target].iter()}
                        if unquote(parts.fragment) not in ids:
                            errors.append(f"Broken fragment: {name} → {link}")
        toc = []
        if nav_path in trees:
            for nav in trees[nav_path].findall(".//h:nav", NS):
                kind = nav.attrib.get("{http://www.idpf.org/2007/ops}type", "")
                if "toc" in kind.split():
                    toc.extend("".join(a.itertext()).strip() for a in nav.findall(".//h:a", NS))
        if not toc:
            errors.append("No navigable table of contents")
        elif any(not title for title in toc):
            errors.append("Empty title in table of contents")
        bodies = [trees[name].find("h:body", NS) for name in spine if name in trees]
        text = "\n".join(" ".join(body.itertext()) for body in bodies if body is not None)
        return {"errors": errors, "toc": toc, "images": image_count,
                "spine_documents": len(spine), "word_count": len(words(text)), "text": text}


def check_expectations(info, expected):
    failures = []
    text = normalize(info["text"])
    for phrase in expected.get("required_text", []):
        if normalize(phrase) not in text:
            failures.append(f"Missing expected text: {phrase}")
    for phrase in expected.get("forbidden_text", []):
        if normalize(phrase) in text:
            failures.append(f"Unexpected text: {phrase}")
    if info["images"] < expected.get("minimum_images", 0):
        failures.append("Fewer embedded images than expected")
    if "toc" in expected and [normalize(t) for t in info["toc"]] != [normalize(t) for t in expected["toc"]]:
        failures.append(f"Table of contents differs: {info['toc']}")
    return failures


def text_coverage(source, output):
    source_counts, output_counts = Counter(words(source)), Counter(words(output))
    if not source_counts:
        return None
    return round(sum((source_counts & output_counts).values()) / sum(source_counts.values()), 4)
