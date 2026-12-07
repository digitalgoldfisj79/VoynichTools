#!/usr/bin/env python3
"""
cipher_scan.py - find cipher references in Italian archive inventory PDFs.

For each PDF, page by page:
  1. read the existing text layer (free, instant);
  2. pages with no text layer are image scans: with --tesseract they are OCR'd
     locally (pdftoppm + tesseract -l ita), one page at a time, and cached in
     ocr_cache.jsonl so an interrupted run resumes where it stopped;
  3. every page's text is searched for cipher terms.

Outputs (in --out):
  hits.csv       file, page, source (text_layer|ocr), word, context, link, archive, fondo
  needs_ocr.csv  image-only pages not yet OCR'd
  summary.csv    per PDF: pages, pages with text layer, pages OCR'd
  ocr_cache.jsonl  {"pdf","page","text"} per OCR'd page (reused on re-runs)

Usage:
  python3 cipher_scan.py PDF_OR_DIR [...] [--tesseract] [--max-ocr-pages N]
                         [--ocr extra.jsonl] [--urls urls.csv] [--out OUTDIR]

  --urls   CSV with columns file,url,archive,fondo so each hit links to PDF#page=N
  --ocr    extra OCR text from another engine (e.g. Mistral OCR / olmOCR for
           handwritten inventories), same JSONL format as ocr_cache.jsonl

Requires: pypdf (pip install pypdf); for --tesseract: poppler-utils and
tesseract with the Italian model (apt install poppler-utils tesseract-ocr tesseract-ocr-ita).
"""
import argparse, csv, json, logging, re, subprocess, sys, tempfile
from pathlib import Path
from pypdf import PdfReader

logging.getLogger('pypdf').setLevel(logging.ERROR)

# Matches zifra, ziffra, zifera, cifra, ciffra, cifera, cyfra, zyfra, chiffre,
# cifrario, cifrate, decifrato, dezifrato, deciferato, ziffratum ...
CIPHER = re.compile(r'[cz]h?[iy]f{1,2}e?r', re.I)
OTHER = re.compile(r'crittogra', re.I)
# Words the pattern would otherwise catch that are not about ciphers
STOP = re.compile(r'(?:lu|cro|cru|pa|vo)cifer|mazzifer', re.I)
MIN_CHARS = 25   # fewer text-layer characters than this = image-only page
CONTEXT = 150


def word_at(text, start, end):
    a, b = start, end
    while a > 0 and text[a-1].isalpha():
        a -= 1
    while b < len(text) and text[b].isalpha():
        b += 1
    return text[a:b]


def find_hits(text):
    out = []
    for rx in (CIPHER, OTHER):
        for m in rx.finditer(text):
            w = word_at(text, m.start(), m.end())
            if STOP.search(w):
                continue
            ctx = text[max(0, m.start()-CONTEXT): m.end()+CONTEXT]
            out.append((w, ' '.join(ctx.split())))
    return out


def ocr_page(pdf, page, dpi=300):
    with tempfile.TemporaryDirectory() as td:
        stem = Path(td) / 'p'
        subprocess.run(['pdftoppm', '-f', str(page), '-l', str(page), '-scale-to', '3300',
                        '-gray', '-png', str(pdf), str(stem)],
                       check=True, capture_output=True)
        img = next(Path(td).glob('p*.png'))
        r = subprocess.run(['tesseract', str(img), 'stdout', '-l', 'ita', '--psm', '6'],
                           capture_output=True, text=True)
        return r.stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('inputs', nargs='+')
    ap.add_argument('--tesseract', action='store_true')
    ap.add_argument('--max-ocr-pages', type=int, default=0, help='0 = no limit')
    ap.add_argument('--ocr')
    ap.add_argument('--urls')
    ap.add_argument('--out', default='.')
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    pdfs = []
    for i in a.inputs:
        p = Path(i)
        pdfs += sorted(p.rglob('*.pdf')) if p.is_dir() else [p]

    meta = {}
    if a.urls:
        with open(a.urls, newline='', encoding='utf-8') as f:
            for r in csv.DictReader(f):
                meta[r['file']] = r

    cache_path = out / 'ocr_cache.jsonl'
    cache = {}
    for src in [cache_path, Path(a.ocr) if a.ocr else None]:
        if src and src.exists():
            with open(src, encoding='utf-8') as f:
                for line in f:
                    r = json.loads(line)
                    cache[(r['pdf'], int(r['page']))] = r.get('text', '')

    hits, needs_ocr, summary = [], [], []
    ocr_done = 0
    cache_f = open(cache_path, 'a', encoding='utf-8')
    for pdf in pdfs:
        try:
            reader = PdfReader(str(pdf))
        except Exception as e:
            summary.append((pdf.name, 0, 0, 0, f'unreadable: {e}'))
            continue
        n_text = n_ocr = 0
        for i, page in enumerate(reader.pages, 1):
            try:
                t = page.extract_text() or ''
            except Exception:
                t = ''
            if len(t.strip()) >= MIN_CHARS:
                n_text += 1
                hits += [(pdf.name, i, 'text_layer', w, c) for w, c in find_hits(t)]
                continue
            key = (pdf.name, i)
            if key not in cache and a.tesseract and (not a.max_ocr_pages or ocr_done < a.max_ocr_pages):
                cache[key] = ocr_page(pdf, i)
                cache_f.write(json.dumps({'pdf': pdf.name, 'page': i, 'text': cache[key]}, ensure_ascii=False) + '\n')
                cache_f.flush()
                ocr_done += 1
            if key in cache:
                n_ocr += 1
                hits += [(pdf.name, i, 'ocr', w, c) for w, c in find_hits(cache[key])]
            else:
                needs_ocr.append(key)
        summary.append((pdf.name, len(reader.pages), n_text, n_ocr, 'ok'))
    cache_f.close()

    def link(name, page):
        u = meta.get(name, {}).get('url', '')
        return f'{u}#page={page}' if u else ''

    with open(out / 'hits.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['file', 'page', 'source', 'word', 'context', 'link', 'archive', 'fondo'])
        for h in hits:
            m = meta.get(h[0], {})
            w.writerow([*h, link(h[0], h[1]), m.get('archive', ''), m.get('fondo', '')])
    with open(out / 'needs_ocr.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['file', 'page'])
        w.writerows(needs_ocr)
    with open(out / 'summary.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['file', 'pages', 'pages_text_layer', 'pages_ocr', 'status'])
        w.writerows(summary)

    print(f'{len(pdfs)} PDFs, {sum(s[1] for s in summary)} pages, '
          f'{ocr_done} OCR\'d this run, {len(needs_ocr)} still need OCR, '
          f'{len(hits)} hits -> {out}/hits.csv')


if __name__ == '__main__':
    sys.exit(main())
