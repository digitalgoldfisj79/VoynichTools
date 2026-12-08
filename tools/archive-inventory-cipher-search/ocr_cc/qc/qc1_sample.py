#!/usr/bin/env python3
"""QC1 step 1: pick T1 pages (text-layer pages of PDFs done in the batch) and V1 pages (batch OCR pages with ink).
Downloads each PDF once into work/pdfs/<inventory_id>.pdf. Output: work/sample.pkl. Re-runnable (cached)."""
import csv, json, os, pickle, random, re, subprocess, sys, urllib.parse, urllib.request
from pathlib import Path
HERE = Path(__file__).parent; OCR = HERE.parent; ROOT = OCR.parent; W = HERE / 'work'; (W / 'pdfs').mkdir(parents=True, exist_ok=True)
UA = 'InventoryCipherFinder/1.0 (research; polite)'; MAXB = 40_000_000; SEED = 20261208
reg = json.load(open(OCR / 'state' / 'registered.json')); id2url = {v['id']: u for u, v in reg.items()}
size = {r['pdf_url']: r['bytes'] for r in csv.DictReader(open(ROOT / 'estimate' / 'results' / 'pdfs.csv'))}
done = sorted(os.listdir(OCR / 'state' / 'done'))

def get(inv):
    dst = W / 'pdfs' / f'{inv}.pdf'
    if not dst.exists():
        url = urllib.parse.quote(id2url[inv], safe=":/?#[]@!$&'()*+,;=%~")
        with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA}), timeout=300) as r:
            dst.write_bytes(r.read())
    return str(dst)

def pages_info(pdf):
    n = int(re.search(r'Pages:\s+(\d+)', subprocess.run(['pdfinfo', pdf], capture_output=True, text=True).stdout).group(1))
    txt = subprocess.run(['pdftotext', '-layout', pdf, '-'], capture_output=True, text=True, timeout=900).stdout.split('\f')
    big = set()
    for line in subprocess.run(['pdfimages', '-list', pdf], capture_output=True, text=True, timeout=900).stdout.splitlines()[2:]:
        f = line.split()
        if len(f) > 4 and int(f[3]) >= 1000 and int(f[4]) >= 1000:
            big.add(int(f[0]))
    return n, txt, big

def ink(pdf, p):
    from PIL import Image
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(['pdftoppm', '-f', str(p), '-l', str(p), '-r', '30', '-gray', '-singlefile', pdf, f'{td}/x'], check=True, capture_output=True)
        h = Image.open(f'{td}/x.pgm').histogram(); return sum(h[:128]) / sum(h)

def ok(inv):
    b = size.get(id2url.get(inv, ''), '')
    return inv in id2url and b.isdigit() and int(b) <= MAXB
rng = random.Random(SEED); cand = [i for i in done if ok(i)]; rng.shuffle(cand)
T1 = {'a': [], 'b': []}; used = set()
for inv in cand:
    if len(T1['a']) >= 20 and len(T1['b']) >= 10 or len(used) >= 80:
        break
    try:
        pdf = get(inv); n, txt, big = pages_info(pdf)
    except Exception as e:
        print('skip', inv[:8], e, file=sys.stderr); continue
    used.add(inv)
    good = [i + 1 for i, t in enumerate(txt[:n]) if len(re.sub(r'\s', '', t)) >= 400]
    rng.shuffle(good)
    for p in good[:2]:
        s = 'a' if p in big else 'b'
        if len(T1[s]) < (20 if s == 'a' else 10):
            T1[s].append({'inv': inv, 'page': p, 'pdf': pdf, 'ref': txt[p - 1], 'other': [q for q in good if q != p][:1]})
    print(f'T1 a={len(T1["a"])} b={len(T1["b"])} after {len(used)} PDFs', file=sys.stderr)
# V1: batch OCR pages, 1 per inventory, ink > 0.2%
ocr_invs = sorted(d for d in os.listdir(OCR / 'state' / 'pages') if ok(d)); rng.shuffle(ocr_invs); V1 = []
for inv in ocr_invs:
    if len(V1) >= 12:
        break
    pages = sorted(int(f[:-5]) for f in os.listdir(OCR / 'state' / 'pages' / inv) if f.endswith('.json')); rng.shuffle(pages)
    try:
        pdf = get(inv)
    except Exception as e:
        print('skip', inv[:8], e, file=sys.stderr); continue
    for p in pages[:6]:
        if ink(pdf, p) > 0.002:
            V1.append({'inv': inv, 'page': p, 'pdf': pdf, 'url': id2url[inv], 'archive': reg[id2url[inv]]['archive'],
                       'text': json.load(open(OCR / 'state' / 'pages' / inv / f'{p}.json'))['text']}); break
pickle.dump({'T1': T1, 'V1': V1, 'seed': SEED}, open(W / 'sample.pkl', 'wb'))
print(f'T1 a={len(T1["a"])} b={len(T1["b"])} V1={len(V1)}')
