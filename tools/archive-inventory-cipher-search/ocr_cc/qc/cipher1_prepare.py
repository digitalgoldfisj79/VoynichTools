#!/usr/bin/env python3
"""CIPHER1 step 1: turn the read-only DB export (work/cipher1/export_raw.json, {rows:[...]}) into candidates.jsonl
(one keyword match per line, with a stable id) and draw the 100-item gold sample from the pre-1500 pool
(seed 20261209; the 2026-12-08 all-period draw, seed 20261208, was withdrawn unlabelled)."""
import collections, hashlib, json, random
from pathlib import Path
W = Path(__file__).parent / 'work' / 'cipher1'
rows = json.load(open(W / 'export_raw.json'))['rows']
seen = collections.Counter(); out = []
for r in rows:
    key = f"{r['inventory_id']}|{r['page_no']}|{r['word']}|{r['pre'][-40:]}"
    seen[key] += 1
    r['id'] = hashlib.sha1(f"{key}|{seen[key]}".encode()).hexdigest()[:12]
    r['link'] = f"{r['pdf_url']}#page={r['page_no']}"
    out.append(r)
with open(W / 'candidates.jsonl', 'w') as f:
    for r in out:
        f.write(json.dumps(r, ensure_ascii=False) + '\n')
# 2026-12-09 amendment: pre-1500 scope. Pool = inventories with year_lo < 1500, or no year range (undated).
pool = [r for r in out if r.get('year_lo') is None or r['year_lo'] < 1500]
gold = random.Random(20261209).sample(pool, 100)
json.dump(gold, open(W / 'gold_sample.json', 'w'), ensure_ascii=False, indent=0)
w = collections.Counter(r['word'].lower() for r in out)
print(f"{len(rows)} rows -> {len(out)} candidates, {len({r['id'] for r in out})} unique ids, "
      f"{len({(r['inventory_id'], r['page_no']) for r in out})} pages, {len({r['inventory_id'] for r in out})} inventories, "
      f"{sum(r['source']=='ocr' for r in out)} from OCR")
print('top words:', w.most_common(15))
print(f"pre-1500 pool: {len(pool)} candidates ({sum(r.get('year_lo') is None for r in pool)} undated) on "
      f"{len({(r['inventory_id'], r['page_no']) for r in pool})} pages in {len({r['inventory_id'] for r in pool})} inventories; "
      f"excluded (year_lo >= 1500): {len(out) - len(pool)}")
g = collections.Counter(r['word'].lower() for r in gold)
print('gold: words', g.most_common(10), '| ocr', sum(r['source']=='ocr' for r in gold), '| archives', len({r['archive'] for r in gold}))
