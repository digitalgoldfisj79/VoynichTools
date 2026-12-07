#!/usr/bin/env python3
"""Stage 2b: per-page text layer via pdftotext. Writes pages/<file>.json =
{"n": pages, "text": {page: text}, "image": [pages with no text layer]}. Skips done files."""
import json, subprocess, sys
from pathlib import Path

HERE = Path(__file__).parent
PDFDIR, OUT = HERE / 'pdfs', HERE / 'pages'
OUT.mkdir(exist_ok=True)
MIN_CHARS = 25

for pdf in sorted(PDFDIR.glob('*.pdf')):
    dest = OUT / (pdf.name + '.json')
    if dest.exists():
        continue
    r = subprocess.run(['pdftotext', '-enc', 'UTF-8', str(pdf), '-'], capture_output=True)
    pages = r.stdout.decode('utf-8', 'replace').split('\f')
    if pages and not pages[-1].strip():
        pages = pages[:-1]
    info = subprocess.run(['pdfinfo', str(pdf)], capture_output=True, text=True).stdout
    n = next((int(l.split()[-1]) for l in info.splitlines() if l.startswith('Pages:')), len(pages))
    text, image = {}, []
    for i in range(1, n + 1):
        t = pages[i - 1] if i - 1 < len(pages) else ''
        if len(t.strip()) >= MIN_CHARS:
            text[i] = t
        else:
            image.append(i)
    tmp = dest.with_suffix('.tmp')
    tmp.write_text(json.dumps({'n': n, 'text': text, 'image': image}, ensure_ascii=False), encoding='utf-8')
    tmp.rename(dest)
    print(f'{pdf.name}: {n} pages, {len(text)} text, {len(image)} image', flush=True)
