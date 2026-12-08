#!/usr/bin/env python3
"""CIPHER1 step 2: label keyword matches CIPHER / NOT / UNSURE with Claude via `claude -p` (tools off, fixed prompt).
Input work/cipher1/candidates.jsonl. Output cache work/cipher1/<model>/<id>.json (resumable, atomic writes).
  python3 cipher1_classify.py --model haiku --set gold        # the 100 gold items (only after Ed's labels are in)
  python3 cipher1_classify.py --model haiku --set rest        # everything except gold
  python3 cipher1_classify.py --model haiku --ids a,b,c       # specific ids (testing)"""
import argparse, concurrent.futures as cf, json, re, subprocess
from pathlib import Path
W = Path(__file__).parent / 'work' / 'cipher1'
PROMPT = (
    "You classify one keyword match from an Italian archival inventory (a finding aid). The matched word is marked «like this». "
    "Decide whether THIS occurrence refers to a cipher in the cryptographic sense: secret or coded writing; a cipher, cipher alphabet "
    "or key (cifrario, cifra, zifra); letters, dispatches or registers written in cipher (in cifra, cifrato, lettere cifrate); "
    "deciphering or decipherments (decifrato, decifrazione); cipher secretaries or cipher offices; cryptography. "
    "Answer NOT for: cifra/cifre meaning a sum of money, amount, figure, number or numerals (e.g. 'la cifra totale', 'cifre arabe', "
    "'in cifre e in lettere'); a monogram, initials, hallmark or mark; a surname (e.g. Ciferri, Cifero) or a place name; "
    "'indecifrabile' meaning illegible handwriting; anything else. "
    "Answer UNSURE only if the excerpt genuinely cannot decide. Judge only from the excerpt; do not guess beyond it. "
    'Reply with JSON only, no other text: {"label": "CIPHER" | "NOT" | "UNSURE", "evidence": "<short quote from the excerpt>"}')
CMD = lambda model: ['claude', '-p', '--model', model, '--tools', '', '--strict-mcp-config', '--no-session-persistence',
                     '--system-prompt', PROMPT, '--output-format', 'json']

def one(r, model):
    f = W / model / f"{r['id']}.json"
    if f.exists():
        return json.loads(f.read_text())
    excerpt = f"Archive: {r['archive']}\nExcerpt: {r['pre']}«{r['word']}»{r['post']}"
    p = subprocess.run(CMD(model), input=excerpt, capture_output=True, text=True, timeout=300)
    out = json.loads(p.stdout or '{}'); txt = out.get('result') or ''
    m = re.search(r'\{.*\}', txt, re.S)
    try:
        ans = json.loads(m.group(0)) if m else {}
    except ValueError:
        ans = {}
    lab = ans.get('label') if ans.get('label') in ('CIPHER', 'NOT', 'UNSURE') else 'PARSE_ERROR'
    u = out.get('usage') or {}
    res = {'id': r['id'], 'label': lab, 'evidence': ans.get('evidence', ''), 'raw': txt[:500], 'model': model,
           'tokens': sum(u.get(k, 0) or 0 for k in ('input_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens', 'output_tokens'))}
    f.parent.mkdir(parents=True, exist_ok=True); t = f.with_suffix('.tmp'); t.write_text(json.dumps(res, ensure_ascii=False)); t.rename(f)
    return res

if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('--model', default='haiku'); ap.add_argument('--set', choices=['gold', 'rest', 'all'])
    ap.add_argument('--ids'); ap.add_argument('--workers', type=int, default=4); a = ap.parse_args()
    cand = [json.loads(l) for l in open(W / 'candidates.jsonl')]
    gold = {r['id'] for r in json.load(open(W / 'gold_sample.json'))}
    if a.ids:
        want = set(a.ids.split(',')); todo = [r for r in cand if r['id'] in want]
    else:
        todo = [r for r in cand if a.set == 'all' or (r['id'] in gold) == (a.set == 'gold')]
    with cf.ThreadPoolExecutor(a.workers) as ex:
        res = list(ex.map(lambda r: one(r, a.model), todo))
    from collections import Counter
    print(a.model, len(res), 'done:', dict(Counter(r['label'] for r in res)), '| tokens/item',
          round(sum(r['tokens'] for r in res) / max(len(res), 1)))
