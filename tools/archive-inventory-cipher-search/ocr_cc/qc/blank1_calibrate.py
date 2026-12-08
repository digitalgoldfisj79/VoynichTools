#!/usr/bin/env python3
"""BLANK1: measure ink on the production render of cached OCR pages, labelled TEXT/BLANK from Haiku's output.
Per-page results cached in work/blank1_ink.pkl (re-runnable). Prints class ink distributions and the threshold test."""
import csv, glob, io, json, os, pickle, random, re, subprocess, sys, tempfile, urllib.parse, urllib.request
from pathlib import Path
from PIL import Image
HERE = Path(__file__).parent; OCR = HERE.parent; W = HERE / 'work'; (W / 'pdfs').mkdir(parents=True, exist_ok=True)
UA = 'InventoryCipherFinder/1.0 (research; polite)'
reg = json.load(open(OCR / 'state' / 'registered.json')); id2url = {v['id']: u for u, v in reg.items()}
size = {r['pdf_url']: r['bytes'] for r in csv.DictReader(open(OCR.parent / 'estimate' / 'results' / 'pdfs.csv'))}
REFUSE = re.compile(r"\b(I can(?:not|'t)|I'm unable|unable to (?:read|transcribe)|no (?:readable )?text|blank page|page is blank|empty page|nothing to transcribe|this (?:page|image) (?:shows|contains))", re.I)

def label(t):
    t = t or ''
    words = re.findall(r'[A-Za-zÀ-ÿ]{3,}', REFUSE.sub('', t))
    if (REFUSE.search(t) and len(t) < 500) or (t.strip() and re.sub(r'\[\?\]|\s', '', t) == ''):
        return 'BLANK'
    return 'TEXT' if len(words) >= 20 and not REFUSE.search(t) else None

def ink_of(jpeg, cut):
    im = Image.open(io.BytesIO(jpeg)).convert('L'); im.thumbnail((350, 350))
    h = im.histogram(); return sum(h[:cut]) / sum(h)

def render(pdf, p):
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(['pdftoppm', '-f', str(p), '-l', str(p), '-scale-to', '2000', '-jpeg', '-jpegopt', 'quality=85', '-singlefile', pdf, f'{td}/x'],
                       check=True, capture_output=True, timeout=300)
        return Path(f'{td}/x.jpg').read_bytes()

def pdf_for(inv):
    dst = W / 'pdfs' / f'{inv}.pdf'
    if not dst.exists():
        url = urllib.parse.quote(id2url[inv], safe=":/?#[]@!$&'()*+,;=%~")
        with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA}), timeout=300) as r:
            dst.write_bytes(r.read())
    return str(dst)

cache_f = W / 'blank1_ink.pkl'; cache = pickle.load(open(cache_f, 'rb')) if cache_f.exists() else {}
invs = [d for d in os.listdir(OCR / 'state' / 'pages') if d in id2url and (size.get(id2url[d]) or '').isdigit() and int(size[id2url[d]]) <= 40_000_000]
rng = random.Random(20261208); rng.shuffle(invs)
heavy = [d for d in invs if d[:8] in ('7f62eb44', '9cd938d1', '6d9177b8', 'f1cfda17', 'e92202cd')]
chosen = heavy + [d for d in invs if d not in heavy][:30]
for inv in chosen:
    pages = sorted(int(f[:-5]) for f in os.listdir(OCR / 'state' / 'pages' / inv) if f.endswith('.json')); rng.shuffle(pages)
    todo = [p for p in pages[:40] if (inv, p) not in cache]
    if not todo:
        continue
    try:
        pdf = pdf_for(inv)
    except Exception as e:
        print('skip', inv[:8], e, file=sys.stderr); continue
    for p in todo:
        t = json.load(open(OCR / 'state' / 'pages' / inv / f'{p}.json'))['text']
        j = render(pdf, p)
        cache[(inv, p)] = {'label': label(t), 'ink128': ink_of(j, 128), 'ink160': ink_of(j, 160), 'ink200': ink_of(j, 200), 'chars': len(t or '')}
    pickle.dump(cache, open(cache_f, 'wb'))
    print(f'{inv[:8]}: {len(todo)} pages measured; total {len(cache)}', file=sys.stderr)
for cut in ('ink128', 'ink160', 'ink200'):
    T = sorted(v[cut] for v in cache.values() if v['label'] == 'TEXT'); B = sorted(v[cut] for v in cache.values() if v['label'] == 'BLANK')
    if not T or not B:
        continue
    b80 = B[int(0.8 * (len(B) - 1))]; t = T[0] / 2
    print(f"{cut}: TEXT n={len(T)} min {T[0]:.5f} p1 {T[len(T)//100]:.5f} median {T[len(T)//2]:.4f} | BLANK n={len(B)} max {B[-1]:.5f} p80 {b80:.5f} median {B[len(B)//2]:.5f}"
          f" | t=minTEXT/2={t:.5f}: BLANK below t {sum(x < t for x in B)/len(B):.1%}, TEXT below p80(BLANK) {sum(x < b80 for x in T)}")
