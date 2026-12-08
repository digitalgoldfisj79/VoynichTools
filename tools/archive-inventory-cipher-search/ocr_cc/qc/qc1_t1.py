#!/usr/bin/env python3
"""QC1 step 2+3: OCR each T1 page from its rendered image (batch settings), cache in work/t1_ocr/, then score
word-F1 vs the PDF text layer with a mismatched-page null. Output: work/t1_scores.pkl and a printed table."""
import collections, concurrent.futures as cf, json, pickle, re, statistics as st, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).parent; W = HERE / 'work'; sys.path.insert(0, str(HERE.parent))
from ocr_claude_code import ask
S = pickle.load(open(W / 'sample.pkl', 'rb')); C = W / 't1_ocr'; C.mkdir(exist_ok=True)
TOK = re.compile(r'[a-zà-ÿ]{4,}')

def render(pdf, p):
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(['pdftoppm', '-f', str(p), '-l', str(p), '-scale-to', '2000', '-jpeg', '-jpegopt', 'quality=85',
                        '-singlefile', pdf, f'{td}/x'], check=True, capture_output=True, timeout=300)
        return Path(f'{td}/x.jpg').read_bytes()

def ocr(item):
    f = C / f"{item['inv']}_{item['page']}.json"
    if not f.exists():
        f.write_text(json.dumps(ask(render(item['pdf'], item['page'])), ensure_ascii=False))
    return json.loads(f.read_text())['text']

def f1(hyp, ref):
    h, r = collections.Counter(TOK.findall(hyp.lower())), collections.Counter(TOK.findall(ref.lower()))
    m = sum((h & r).values()); P = m / max(sum(h.values()), 1); R = m / max(sum(r.values()), 1)
    return (2 * P * R / (P + R) if P + R else 0.0), R

def reftext(pdf, p):
    return subprocess.run(['pdftotext', '-layout', '-f', str(p), '-l', str(p), pdf, '-'], capture_output=True, text=True).stdout

items = [dict(it, stratum=s) for s in 'ab' for it in S['T1'][s]]
with cf.ThreadPoolExecutor(2) as ex:
    hyps = list(ex.map(ocr, items))
rows = []
for it, h in zip(items, hyps):
    F, R = f1(h, it['ref'])
    nulls = [f1(h, reftext(it['pdf'], q))[0] for q in it['other']]
    rows.append({**{k: it[k] for k in ('inv', 'page', 'stratum')}, 'f1': F, 'recall': R, 'null': nulls[0] if nulls else None,
                 'ref_words': len(TOK.findall(it['ref'].lower())), 'hyp_words': len(TOK.findall(h.lower()))})
pickle.dump(rows, open(W / 't1_scores.pkl', 'wb'))
print('| stratum | inventory | page | ref words | OCR words | word-F1 | recall | null F1 (other page) |\n|---|---|---|---|---|---|---|---|')
for r in rows:
    print(f"| {r['stratum']} | {r['inv'][:8]} | {r['page']} | {r['ref_words']} | {r['hyp_words']} | {r['f1']:.3f} | {r['recall']:.3f} | "
          + (f"{r['null']:.3f}" if r['null'] is not None else '–') + ' |')
for s in 'ab':
    R = [r for r in rows if r['stratum'] == s]; N = [r['null'] for r in R if r['null'] is not None]
    if R:
        print(f"stratum {s}: n={len(R)} median F1 {st.median(r['f1'] for r in R):.3f} (min {min(r['f1'] for r in R):.3f}); "
              f"null mean {st.mean(N):.3f} sd {st.pstdev(N):.3f} (n={len(N)})")
