#!/usr/bin/env python3
"""OCR inventory pages with Claude Haiku through Claude Code (`claude -p`), i.e. under a Claude subscription
instead of a pay-per-token API key.

Each page: rendered to JPEG (long side 2000 px, as in the validated bake-off route), sent to
`claude -p --model haiku` as an image block on stdin (stream-json), with NO tools, no MCP servers, no session
saved, and the fixed transcription prompt as the whole system prompt. One process per page, run in parallel.
Output: out/<pdf-name>/<page>.json  {text, model, usage, seconds} — same layout the loader (load_pages.py) reads.
Resumable: pages already in out/ are skipped. Failures go to out/<pdf-name>/<page>.fail.txt.

Needs: Claude Code installed and signed in with your subscription (`claude` then /login once), poppler-utils.
Do NOT pass --bare (bare mode ignores subscription sign-in and wants an API key).

Examples
  python3 ocr_claude_code.py --pdf s15_inventario.pdf --pages 1-50 --workers 4
  python3 ocr_claude_code.py --list todo.csv --workers 6        # CSV with columns: pdf,page
  python3 ocr_claude_code.py --images pages2/ --workers 4        # a folder of page images (the re-test set)
"""
import argparse, base64, concurrent.futures as cf, csv, json, os, subprocess, sys, tempfile, time
from pathlib import Path

PROMPT = ("Transcribe all the text on this page exactly as it is written. Keep the original spelling, "
          "capitalisation, abbreviations, punctuation, numbers and line breaks. Do not correct, modernise, "
          "expand, translate or summarise anything, and do not add any commentary. "
          "Write [?] for a word you cannot read. Do not use square brackets for anything else. "
          "Words written between the lines or in the margin: transcribe them inline where they appear, "
          "with no label or description. Output only the transcription.")
CMD = ['claude', '-p', '--model', 'haiku', '--tools', '', '--strict-mcp-config', '--no-session-persistence',
       '--system-prompt', PROMPT, '--input-format', 'stream-json', '--output-format', 'stream-json', '--verbose']


def render(pdf, page, tmp):
    stem = Path(tmp) / f'p{page}'
    subprocess.run(['pdftoppm', '-f', str(page), '-l', str(page), '-scale-to', '2000', '-jpeg', '-jpegopt',
                    'quality=85', '-singlefile', str(pdf), str(stem)], check=True, capture_output=True, timeout=300)
    return stem.with_suffix('.jpg').read_bytes()


def ask(jpeg):
    msg = {'type': 'user', 'message': {'role': 'user', 'content': [
        {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/jpeg', 'data': base64.b64encode(jpeg).decode()}},
        {'type': 'text', 'text': 'Transcribe this page.'}]}}
    t0 = time.time()
    p = subprocess.run(CMD, input=json.dumps(msg) + '\n', capture_output=True, text=True, timeout=600)
    result = None
    for line in p.stdout.splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if ev.get('type') == 'result':
            result = ev
    if not result or result.get('is_error'):
        raise RuntimeError((result or {}).get('result') or p.stderr[-500:] or 'no result')
    return {'text': result.get('result', ''), 'model': 'claude-code haiku', 'usage': result.get('usage'),
            'seconds': round(time.time() - t0, 1)}


def one(job, out):
    src, page, name = job
    dst = out / name / f'{page}.json'
    if dst.exists():
        return 'skip'
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            jpeg = Path(src).read_bytes() if page is None else render(src, page, tmp)
            res = ask(jpeg)
        tmpf = dst.with_suffix('.tmp')
        tmpf.write_text(json.dumps(res, ensure_ascii=False), encoding='utf-8')
        tmpf.rename(dst)
        return 'ok'
    except Exception as e:
        dst.with_suffix('.fail.txt').write_text(f'{type(e).__name__}: {e}')
        return 'fail'


def pages(spec):
    out = []
    for part in spec.split(','):
        a, _, b = part.partition('-')
        out += list(range(int(a), int(b or a) + 1))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pdf'); ap.add_argument('--pages')
    ap.add_argument('--list', help='CSV with columns pdf,page')
    ap.add_argument('--images', help='folder of .jpg/.png page images')
    ap.add_argument('--out', default='out')
    ap.add_argument('--workers', type=int, default=4)
    a = ap.parse_args()
    out = Path(a.out)
    jobs = []
    if a.pdf:
        jobs = [(a.pdf, p, Path(a.pdf).name) for p in pages(a.pages)]
    elif a.list:
        jobs = [(r['pdf'], int(r['page']), Path(r['pdf']).name) for r in csv.DictReader(open(a.list))]
    elif a.images:
        jobs = [(str(f), None, 'images') for f in sorted(Path(a.images).iterdir()) if f.suffix.lower() in ('.jpg', '.jpeg', '.png')]
        jobs = [(s, None, n) for s, _, n in jobs]
    if not jobs:
        sys.exit('nothing to do: give --pdf and --pages, --list, or --images')
    # images mode stores by image stem
    def run(j):
        if j[1] is None:
            stem = Path(j[0]).stem
            dst = out / 'images' / f'{stem}.json'
            if dst.exists():
                return 'skip'
            dst.parent.mkdir(parents=True, exist_ok=True)
            try:
                res = ask(Path(j[0]).read_bytes())
                dst.write_text(json.dumps(res, ensure_ascii=False), encoding='utf-8'); return 'ok'
            except Exception as e:
                dst.with_suffix('.fail.txt').write_text(f'{type(e).__name__}: {e}'); return 'fail'
        return one(j, out)
    from collections import Counter
    c = Counter()
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for r in ex.map(run, jobs):
            c[r] += 1
            print(dict(c), end='\r', flush=True)
    print(dict(c))
    used = [json.load(open(f))['usage'] for f in out.rglob('*.json')]
    tok = [(u or {}).get('input_tokens', 0) + (u or {}).get('cache_read_input_tokens', 0) + (u or {}).get('cache_creation_input_tokens', 0) + (u or {}).get('output_tokens', 0) for u in used]
    if tok:
        print(f'pages done: {len(tok)}; mean tokens per page (in+cache+out): {sum(tok) / len(tok):,.0f}')


if __name__ == '__main__':
    main()
