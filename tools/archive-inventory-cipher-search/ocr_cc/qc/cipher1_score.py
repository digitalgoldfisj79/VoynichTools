#!/usr/bin/env python3
"""CIPHER1 step 3: score classifiers and baselines against Ed's gold labels (work/cipher1/gold_labels.csv: id,label,note).
Precision/recall/F1 for CIPHER with counts and Wilson 95% intervals; UNSURE gold items excluded and reported."""
import csv, json, math, os, re, sys
from pathlib import Path
W = Path(os.environ.get('CIPHER1_DIR', Path(__file__).parent / 'work' / 'cipher1'))
gold = {r['id']: r for r in json.load(open(W / 'gold_sample.json'))}
lab = {r['id']: r['label'].strip().upper() for r in csv.DictReader(open(W / 'gold_labels.csv')) if r['label'].strip()}
missing = [i for i in gold if i not in lab]
def wilson(k, n):
    if n == 0: return (float('nan'),) * 2
    p, z = k / n, 1.96; d = 1 + z * z / n; c = (p + z * z / (2 * n)) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h
B1 = re.compile(r'decifr|cifrar|cifrat|crittogr', re.I)
def b1(r):
    w = r['word'].lower(); return 'CIPHER' if B1.search(w) or w == 'cifre' or (w == 'cifra' and r['pre'].lower().rstrip().endswith(' in')) else 'NOT'
preds = {'B0 keyword only': {i: 'CIPHER' for i in gold}, 'B1 strong-term rule': {i: b1(r) for i, r in gold.items()}}
for m in sorted(p.name for p in W.iterdir() if p.is_dir()):
    got = {i: json.load(open(W / m / f'{i}.json'))['label'] for i in gold if (W / m / f'{i}.json').exists()}
    if len(got) == len(gold): preds[f'{m} (model)'] = got
    else: print(f'{m}: only {len(got)}/{len(gold)} gold items classified, not scored')
use = [i for i in gold if lab.get(i) in ('CIPHER', 'NOT')]
print(f"gold labels: {len(lab)}/{len(gold)} (missing {len(missing)}); CIPHER {sum(lab[i]=='CIPHER' for i in use)}, NOT {sum(lab[i]=='NOT' for i in use)}, "
      f"UNSURE {sum(v=='UNSURE' for v in lab.values())} (excluded)")
print('| method | TP | FP | FN | precision [95% CI] | recall [95% CI] | F1 | model UNSURE/err on scored items |\n|---|---|---|---|---|---|---|---|')
for name, p in preds.items():
    tp = sum(lab[i] == 'CIPHER' and p[i] == 'CIPHER' for i in use); fp = sum(lab[i] == 'NOT' and p[i] == 'CIPHER' for i in use)
    fn = sum(lab[i] == 'CIPHER' and p[i] != 'CIPHER' for i in use); other = sum(p[i] not in ('CIPHER', 'NOT') for i in use)
    P = tp / (tp + fp) if tp + fp else float('nan'); R = tp / (tp + fn) if tp + fn else float('nan'); F = 2 * P * R / (P + R) if P + R else float('nan')
    pl, ph = wilson(tp, tp + fp); rl, rh = wilson(tp, tp + fn)
    print(f'| {name} | {tp} | {fp} | {fn} | {P:.3f} [{pl:.2f}–{ph:.2f}] | {R:.3f} [{rl:.2f}–{rh:.2f}] | {F:.3f} | {other} |')
