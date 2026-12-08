#!/usr/bin/env python3
"""Score a Claude Code OCR run on the 20 test pages (pre-registered 2026-12-08, see RESULTS).
Run first:  python3 ../ocr_claude_code.py --images pages --out out --workers 4
Then:       python3 score_test.py
Pass = cipher forms 9/9, 0 false forms on tn pages, 0 brackets other than [?] (2026-12-08 fix: any bracket counts, not just ones matching a word list), handwritten mean overlap >= 0.80."""
import json, re
from collections import Counter
from pathlib import Path
H = Path(__file__).parent
gold = json.load(open(H / 'gold.json')); ref = json.load(open(H / 'reference.json'))
CIPH = re.compile(r'[a-zà-ÿ]*(?:[cz]h?[iy]f{1,2}e?r|crittogra)[a-zà-ÿ]*'); STOP = re.compile(r'(?:lu|cro|cru|pa|vo)cifer|mazzifer')
ED = re.compile(r'annot|nota|margin|illeg|timbro|firma|cancell|aggiunt|interlin|stamp|sic\b', re.I); TOK = re.compile(r'[a-zà-ÿ]{4,}')
SRC = {pid: set(re.findall(r'\[([^\]]*)\]', r['api_haiku_text'])) for pid, r in ref.items()}  # brackets printed in the source itself
hit = tot = false = 0; ed = []; ov = []; toks = []; missing = []
for pid, r in sorted(ref.items()):
    f = H / 'out' / 'images' / f'{pid}.json'
    if not f.exists():
        missing.append(pid); continue
    j = json.load(open(f)); s = j['text']; low = s.lower(); u = j.get('usage') or {}
    toks.append(u.get('input_tokens', 0) + u.get('cache_read_input_tokens', 0) + u.get('cache_creation_input_tokens', 0) + u.get('output_tokens', 0))
    forms = Counter(m for m in CIPH.findall(low) if not STOP.search(m))
    ed += [(pid, b) for b in re.findall(r'\[([^\]]*)\]', s) if b.strip() != '?' and b.strip() not in SRC.get(pid, set())]
    if pid in gold:
        g = gold[pid]
        if g:
            hit += sum(min(forms.get(w, 0), n) for w, n in g.items()); tot += sum(g.values())
        else:
            false += sum(forms.values())
    if r['kind'] == 'handwritten':
        a = set(TOK.findall(low)); b = set(TOK.findall(r['api_haiku_text'].lower()))
        ov.append(len(a & b) / len(a) if a else 0)
print(f'missing: {missing}')
print(f'cipher forms {hit}/{tot}; false forms on no-hit pages {false}; editorial brackets {ed}')
print(f'handwritten mean overlap {sum(ov)/len(ov):.2f}' if ov else 'no handwritten pages scored')
print(f'tokens per page: mean {sum(toks)/len(toks):,.0f}, min {min(toks):,}, max {max(toks):,}' if toks else '')
ok = not missing and hit == tot and false == 0 and not ed and ov and sum(ov) / len(ov) >= 0.80
print('PASS' if ok else 'NOT PASSED')
