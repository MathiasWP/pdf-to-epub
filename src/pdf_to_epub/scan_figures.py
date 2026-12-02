"""Recover substantial non-text ink left behind by OCR layout detection."""
import numpy as np
from PIL import Image, ImageFilter
import pymupdf


def residual_regions(page, boxes):
    scale = 2
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csGRAY, alpha=False)
    pixels = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
    ink = pixels < 225
    for box in boxes:
        x0, y0, x1, y1 = [int(v * scale) for v in (box.x0, box.y0, box.x1, box.y1)]
        ink[max(0, y0 - 6):min(pix.height, y1 + 6), max(0, x0 - 6):min(pix.width, x1 + 6)] = False
    # Join tiny scan gaps before connected-component analysis, without an OpenCV dependency.
    mask = np.asarray(Image.fromarray(ink.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(3))) > 0
    parents, records, previous = [], [], []

    def root(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    for y, row in enumerate(mask):
        changes = np.diff(np.pad(row.astype(np.int8), (1, 1)))
        starts, ends = np.flatnonzero(changes == 1), np.flatnonzero(changes == -1)
        current, cursor = [], 0
        for start, end in zip(starts, ends):
            index = len(parents)
            parents.append(index)
            records.append((int(start), y, int(end), y + 1, int(ink[y, start:end].sum())))
            while cursor < len(previous) and previous[cursor][1] < start:
                cursor += 1
            for left, right, prior in previous[cursor:]:
                if left > end:
                    break
                parents[root(prior)] = root(index)
            current.append((start, end, index))
        previous = current
    groups = {}
    for i, (x0, y0, x1, y1, area) in enumerate(records):
        identifier = root(i)
        if identifier not in groups:
            groups[identifier] = [x0, y0, x1, y1, area]
        else:
            group = groups[identifier]
            group[:] = [min(group[0], x0), min(group[1], y0), max(group[2], x1), max(group[3], y1), group[4] + area]
    regions = []
    for x0, y0, x1, y1, area in groups.values():
        if area < 400 or x1 - x0 < 15 or y1 - y0 < 15:
            continue
        if x0 < 8 or y0 < 8 or x1 > pix.width - 8 or y1 > pix.height - 8:
            continue
        rect = pymupdf.Rect(x0 / scale - 2, y0 / scale - 2, x1 / scale + 2, y1 / scale + 2) & page.rect
        if rect.get_area() < page.rect.get_area() * .6:
            regions.append(rect)
    # Too many components usually mean scan noise or a failed text mask, not 30 illustrations.
    return regions if len(regions) <= 20 else []
