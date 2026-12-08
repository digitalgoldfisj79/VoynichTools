#!/usr/bin/env python3
"""Per-page verification of ocr_cc test runs (cipher forms, overlap both directions,
run-to-run Jaccard, all non-[?] brackets). Usage: python3 verify_runs.py <test_dir> <out_dir1> [<out_dir2>]"""
import json, re, sys
from collections import Counter
from pathlib import Path
T = Path(sys.argv[1]); runs = [Path(p) for p in sys.argv[2:]]
ref = json.load(open(T / 'reference.json')); gold = json.load(open(T / 'gold.json'))
CIPH = re.compile(r'[a-zà-ÿ]*(?:[cz]h?[iy]f{1,2}e?r|crittogra)[a-zà-ÿ]*'); STOP = re.compile(r'(?:lu|cro|cru|pa|vo)cifer|mazzifer')
TOK = re.compile(r'[a-zà-ÿ]{4,}')
for pid, r in sorted(ref.items()):
    b = set(TOK.findall(r['api_haiku_text'].lower())); row = [pid, r['kind']]; toks = []
    for d in runs:
        t = json.load(open(d / 'images' / f'{pid}.json'))['text']; low = t.lower(); a = set(TOK.findall(low)); toks.append(a)
        forms = dict(Counter(m for m in CIPH.findall(low) if not STOP.search(m)))
        br = [x for x in re.findall(r'\[([^\]]*)\]', t) if x.strip() != '?']
        row += [forms, f'{len(a&b)/len(a) if a else 0:.2f}', f'{len(a&b)/len(b) if b else 0:.2f}', br]
    if len(toks) == 2:
        row.append(f'J={len(toks[0]&toks[1])/len(toks[0]|toks[1]):.2f}')
    print(*row, gold.get(pid, '-'), sep=' | ')
