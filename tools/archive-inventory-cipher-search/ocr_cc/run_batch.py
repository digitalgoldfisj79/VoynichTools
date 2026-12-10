#!/usr/bin/env python3
"""One unattended batch: take inventory PDFs from the estimate's list, register them in the app, download each,
keep text-layer pages, OCR scanned pages with Claude Haiku through Claude Code (`claude -p`), redo any page whose
output has a bracket other than [?], push everything to the app, stop cleanly at --hours.

Run where Claude Code is signed in with your subscription:
  export WORKER_API_URL=https://cipher-archive-compass.lovable.app/api/public/worker
  export WORKER_TOKEN=...            # the app's WORKER_TOKEN secret
  python3 run_batch.py --hours 5 --workers 8
Fallback backend (pay-per-token): --backend openrouter with OPENROUTER_API_KEY set.

Resumable at every level: registered inventories are cached in state/registered.json; each OCR'd page is cached in
state/pages/<inventory_id>/<page>.json before upload; PDFs marked done in the app are skipped.
Each run writes state/runs/<UTC time>.json with pages done, tokens, flags, failures and what is left.
"""
import argparse, base64, collections, concurrent.futures as cf, csv, json, os, random, re, signal, subprocess, sys, tempfile, threading, time
import urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from ocr_claude_code import PROMPT, ask as ask_claude  # noqa: E402

STATE = HERE / 'state'; (STATE / 'pages').mkdir(parents=True, exist_ok=True); (STATE / 'runs').mkdir(exist_ok=True)
PDF_LIST = HERE.parent / 'estimate' / 'results' / 'pdfs.csv'
BAD_BRACKET = re.compile(r'\[(?!\?\])([^\]]*)\]')
# Printed inventories use brackets themselves ([6°], [43r], [1372 (?)], [...]); retrying cannot remove those and
# only multiplies tokens. Retry only when a bracket reads like model commentary (description of the page).
COMMENTARY = re.compile(r'annot|nota|margin|illeg|timbro|firma|cancell|aggiunt|interlin|stamp|\bsic\b|\brow\b|column|colonn|'
                        r'\briga|\bpage\b|pagina|\btext\b|\bword|unclear|crossed|blank|written|seal|sigill|stemm|riferim|'
                        r'number|\b(?:the|of|and|no|not|with|see)\b', re.I)
MAX_TRIES = 2
# Blank-page skip (RESULTS.md, BLANK1, 2026-12-08): share of pixels darker than 200 on the render shrunk to 350 px.
# Real faint type measured >= 0.0066; t = 0.00006 (~5 dark pixels) skipped 82% of pages Haiku called blank and 0 text pages.
BLANK_CUT, BLANK_INK = 200, 0.00006


def ink(jpeg):
    try:
        from PIL import Image
        import io
        im = Image.open(io.BytesIO(jpeg)).convert('L'); im.thumbnail((350, 350))
        h = im.histogram(); return sum(h[:BLANK_CUT]) / sum(h)
    except Exception:  # no Pillow or unreadable image: never skip
        return 1.0


# Network-outage guard (2026-12-09: a container restart turned ~123 queued PDFs into instant failures).
NET_ERR = re.compile(r'Connection (?:reset|refused|aborted)|Temporary failure in name resolution|Name or service not known|'
                     r'Network is unreachable|No route to host|timed out|Remote end closed|RemoteDisconnected|IncompleteRead|'
                     r'EOF occurred|Could not resolve|curl: \(\d+\)|ECONNRESET|ENOTFOUND|ETIMEDOUT|socket hang up|'
                     r'urlopen error', re.I)


def is_network_error(e):
    import urllib.error, http.client, socket
    if isinstance(e, urllib.error.HTTPError):  # the server answered: the network works
        return False
    if isinstance(e, (urllib.error.URLError, ConnectionError, TimeoutError, socket.timeout, http.client.HTTPException)):
        return True
    return bool(NET_ERR.search(f'{type(e).__name__}: {e}'))


def network_ok():
    """True if the app's host answers at all (any HTTP status)."""
    host = urllib.parse.urlsplit(os.environ.get('WORKER_API_URL', 'https://cipher-archive-compass.lovable.app')).netloc
    r = subprocess.run(['curl', '-sS', '-m', '20', '-o', '/dev/null', '-w', '%{http_code}', f'https://{host}/'], capture_output=True, text=True)
    return r.stdout.strip() not in ('', '000')


def commentary(text):
    return [b for b in BAD_BRACKET.findall(text) if COMMENTARY.search(b)]
UA = 'InventoryCipherFinder/1.0 (research; polite)'
MAX_BYTES = 400_000_000
LOCK = threading.Lock()
STATS = collections.Counter()


def api(action, body):
    url = os.environ['WORKER_API_URL'].rstrip('/') + '/' + action
    data = json.dumps(body, ensure_ascii=False).encode()
    for attempt in range(4):
        try:
            r = subprocess.run(['curl', '-sS', '-m', '180', '-X', 'POST', '-H', f"Authorization: Bearer {os.environ['WORKER_TOKEN']}",
                                '-H', 'Content-Type: application/json', '--data-binary', '@-', url], input=data, capture_output=True)
            out = json.loads(r.stdout or b'{}')
            if 'error' in out:
                raise RuntimeError(out)
            return out
        except Exception as e:
            err = e; time.sleep(5 * (attempt + 1))
    raise RuntimeError(f'{action}: {err}')


def ask_openrouter(jpeg):
    body = {'model': 'anthropic/claude-haiku-5.5', 'temperature': 0, 'max_tokens': 6000, 'usage': {'include': True},
            'messages': [{'role': 'system', 'content': PROMPT}, {'role': 'user', 'content': [
                {'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + base64.b64encode(jpeg).decode()}},
                {'type': 'text', 'text': 'Transcribe this page.'}]}]}
    req = urllib.request.Request('https://openrouter.ai/api/v1/chat/completions', data=json.dumps(body).encode(),
                                 headers={'Authorization': f"Bearer {os.environ['OPENROUTER_API_KEY']}", 'Content-Type': 'application/json'})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=180) as r:
        resp = json.loads(r.read())
    return {'text': resp['choices'][0]['message']['content'] or '', 'model': resp.get('model'), 'usage': resp.get('usage'),
            'seconds': round(time.time() - t0, 1)}


def tokens(u):
    u = u or {}
    return sum(u.get(k, 0) or 0 for k in ('input_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens', 'output_tokens',
                                          'prompt_tokens', 'completion_tokens'))


def ocr_page(ask, pdf, page, inv_id):
    cache = STATE / 'pages' / inv_id / f'{page}.json'
    if cache.exists():
        return json.loads(cache.read_text())
    with tempfile.TemporaryDirectory() as td:
        stem = Path(td) / 'p'
        subprocess.run(['pdftoppm', '-f', str(page), '-l', str(page), '-scale-to', '2000', '-jpeg', '-jpegopt', 'quality=85',
                        '-singlefile', pdf, str(stem)], check=True, capture_output=True, timeout=300)
        jpeg = stem.with_suffix('.jpg').read_bytes()
    k = ink(jpeg)
    if k < BLANK_INK:  # no OCR call: upload an empty page that says why, so it stays auditable
        res = {'text': '', 'model': f'skipped: blank page (ink {k:.6f})', 'usage': None, 'flag': None, 'source_brackets': 0,
               'tries': 0, 'tokens': 0, 'ink': k, 'skipped': 'blank'}
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(res, ensure_ascii=False))
        with LOCK:
            STATS['blank_skipped'] += 1
        return res
    res, tries, used = None, 0, 0
    while tries < MAX_TRIES:
        tries += 1
        res = ask(jpeg)
        used += tokens(res.get('usage'))
        if not commentary(res['text']):
            break
    res['flag'] = 'stray_bracket' if commentary(res['text']) else None
    res['source_brackets'] = len(BAD_BRACKET.findall(res['text'])) - len(commentary(res['text']))
    res['tries'] = tries; res['tokens'] = used; res['ink'] = k
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(res, ensure_ascii=False))
    with LOCK:
        STATS['ocr_pages'] += 1; STATS['tokens'] += used; STATS['retries'] += tries - 1
        if res['flag']:
            STATS['flagged'] += 1
        if res['source_brackets']:
            STATS['source_bracket_pages'] += 1
    return res


def download(url, dst):
    # Some list URLs carry raw spaces or non-ASCII letters; percent-encode them (existing %XX escapes are kept).
    url = urllib.parse.quote(url, safe=":/?#[]@!$&'()*+,;=%~")
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=300) as r, open(dst, 'wb') as fh:
        n = 0
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            n += len(b)
            if n > MAX_BYTES:
                raise RuntimeError('file over 400 MB')
            fh.write(b)
    return n


def process(inv, ocr_pool, ask, stop_at, per_pdf):
    inv_id, url = inv['id'], inv['pdf_url']
    with tempfile.TemporaryDirectory() as td:
        pdf = os.path.join(td, 'x.pdf')
        size = download(url, pdf)
        info = subprocess.run(['pdfinfo', pdf], capture_output=True, text=True, timeout=120).stdout
        n = int(re.search(r'Pages:\s+(\d+)', info).group(1))
        txt = subprocess.run(['pdftotext', '-layout', pdf, '-'], capture_output=True, text=True, timeout=900).stdout.split('\f')
        txt += [''] * (n - len(txt))
        text_pages = [{'page_no': i + 1, 'text': t, 'source': 'text_layer'} for i, t in enumerate(txt[:n]) if len(re.sub(r'\s', '', t)) >= 25]
        scanned = [i + 1 for i, t in enumerate(txt[:n]) if len(re.sub(r'\s', '', t)) < 25]
        api('update_inventory', {'inventory_id': inv_id, 'status': 'ocr' if scanned else 'splitting', 'page_count': n,
                                 'file_size': size, 'text_layer_pages': len(text_pages), 'scanned_pages': len(scanned)})
        for i in range(0, len(text_pages), 300):
            api('put_pages', {'inventory_id': inv_id, 'pages': text_pages[i:i + 300]})
        # Sliding window: at most per_pdf pages of this PDF queued at once, so one large scan cannot fill the shared
        # OCR queue and starve the other PDFs in flight.
        it, futs, done_pages = iter(scanned), {}, []
        for p in it:
            futs[ocr_pool.submit(ocr_page, ask, pdf, p, inv_id)] = p
            if len(futs) >= per_pdf:
                break
        while futs:
            fin, _ = cf.wait(futs, return_when=cf.FIRST_COMPLETED)
            for f in fin:
                page = futs.pop(f); r = f.result()
                model = r.get('model') if r.get('skipped') else (r.get('model') or 'haiku') + (' [flag: stray bracket]' if r.get('flag') else '')
                done_pages.append({'page_no': page, 'text': r['text'], 'source': 'ocr', 'model': model})
                nxt = next(it, None)
                if nxt is not None:
                    futs[ocr_pool.submit(ocr_page, ask, pdf, nxt, inv_id)] = nxt
            if len(done_pages) >= 100:
                api('put_pages', {'inventory_id': inv_id, 'pages': done_pages}); done_pages = []
        if done_pages:
            api('put_pages', {'inventory_id': inv_id, 'pages': done_pages})
    api('update_inventory', {'inventory_id': inv_id, 'status': 'done'})
    with LOCK:
        STATS['pdfs_done'] += 1; STATS['text_pages'] += len(text_pages); STATS['bytes'] += size


def register_all():
    reg_file = STATE / 'registered.json'
    reg = json.loads(reg_file.read_text()) if reg_file.exists() else {}
    rows = [r for r in csv.DictReader(open(PDF_LIST)) if r['kind'] == 'inventory']
    by_arch = collections.defaultdict(list)
    for r in rows:
        if r['pdf_url'] not in reg:
            by_arch[r['archive']].append(r)
    for arch, items in by_arch.items():
        for i in range(0, len(items), 25):  # small chunks: the server reads rows back by URL list, which overflows on long lists
            chunk = [{'pdf_url': r['pdf_url'], 'file_size': int(r['bytes']) if r['bytes'] not in ('', 'None') else None} for r in items[i:i + 25]]
            try:
                out = api('register_inventories', {'archive_name': arch, 'items': chunk})
            except Exception as e:
                print('register failed', arch, e, flush=True); continue
            for inv in out['inventories']:
                reg[inv['pdf_url']] = {'id': inv['id'], 'status': inv['status'], 'archive': arch}
        reg_file.write_text(json.dumps(reg))
    return reg


def main():
    global BLANK_INK
    ap = argparse.ArgumentParser()
    ap.add_argument('--hours', type=float, default=5)
    ap.add_argument('--workers', type=int, default=8, help='parallel OCR calls')
    ap.add_argument('--dl-workers', type=int, default=6, help='PDFs in flight (never two from one host)')
    ap.add_argument('--per-pdf', type=int, help='max OCR pages of one PDF queued at once (default: --workers)')
    ap.add_argument('--backend', choices=['claude', 'openrouter'], default='claude')
    ap.add_argument('--archive', help='only this archive (exact name), e.g. for a test')
    ap.add_argument('--max-pdfs', type=int)
    ap.add_argument('--only-url', help='process just this PDF (testing)')
    ap.add_argument('--blank-ink', type=float, default=BLANK_INK, help='skip OCR below this ink share (0 = never skip)')
    ap.add_argument('--retry-dead', action='store_true', help='also try PDFs listed in dead_links.txt (past HTTP 404s)')
    ap.add_argument('--net-fail-limit', type=int, default=3, help='consecutive network errors that mean an outage')
    ap.add_argument('--max-outage-min', type=float, default=30, help='stop cleanly after this long without network')
    ap.add_argument('--skip-host', action='append', default=[], help='leave PDFs on this host queued (repeatable), '
                    'e.g. a site that refuses downloads')
    a = ap.parse_args()
    per_pdf = a.per_pdf or a.workers
    BLANK_INK = a.blank_ink
    ask = ask_claude if a.backend == 'claude' else ask_openrouter
    t0 = time.time(); stop_at = t0 + a.hours * 3600 - 25 * 60    # stop starting new PDFs 25 min before the end
    reg = register_all()
    todo = [{'id': v['id'], 'pdf_url': u, 'archive': v['archive']} for u, v in reg.items() if v['status'] != 'done'
            and not (STATE / 'done' / v['id']).exists() and (not a.archive or v['archive'] == a.archive)
            and (not a.only_url or u == a.only_url) and urllib.parse.urlsplit(u).netloc not in a.skip_host]
    dead_file = HERE / 'dead_links.txt'
    dead = set() if a.retry_dead or not dead_file.exists() else {
        l.strip() for l in dead_file.read_text().splitlines() if l.strip() and not l.startswith('#')}
    n0 = len(todo); todo = [x for x in todo if x['pdf_url'] not in dead]
    if n0 - len(todo):
        print(f'skipping {n0 - len(todo)} PDFs listed in dead_links.txt (past HTTP 404; --retry-dead to include)', flush=True)
    random.Random(408).shuffle(todo)
    if a.max_pdfs:
        todo = todo[:a.max_pdfs]
    print(f'{len(todo)} PDFs to do; stop starting new ones at {time.strftime("%H:%M", time.localtime(stop_at))}', flush=True)
    busy_hosts, failures = set(), []
    net = {'consec': 0, 'down_since': None, 'last_probe': 0.0, 'requeued': set()}
    live = STATE / 'runs' / (time.strftime('%Y%m%dT%H%MZ', time.gmtime(t0)) + '_live.json')

    def write_summary(stopped=None):
        summary = dict(STATS, failures=failures, left=len(todo), minutes=round((time.time() - t0) / 60, 1),
                       tokens_per_ocr_page=round(STATS['tokens'] / STATS['ocr_pages']) if STATS['ocr_pages'] else None,
                       backend=a.backend, skipped_hosts=a.skip_host, stopped=stopped)
        out = STATE / 'runs' / (time.strftime('%Y%m%dT%H%MZ', time.gmtime()) + '.json')
        out.write_text(json.dumps(summary, indent=1))
        return summary, out

    def checkpoint():  # overwritten every loop, so a hard kill (container restart) still leaves the numbers
        live.write_text(json.dumps(dict(STATS, failures=failures, left=len(todo), minutes=round((time.time() - t0) / 60, 1),
                                        stopped='running (live checkpoint)', updated=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())), indent=1))

    def net_check():
        """During an outage: probe once a minute; resume when the app's host answers; stop cleanly after max_outage."""
        if net['down_since'] is None or time.time() - net['last_probe'] < 60:
            return
        net['last_probe'] = time.time()
        if network_ok():
            print(f"network back after {(time.time() - net['down_since']) / 60:.1f} min; resuming", flush=True)
            net['down_since'] = None; net['consec'] = 0
        elif time.time() - net['down_since'] > a.max_outage_min * 60:
            _, out = write_summary(stopped='network_outage')
            print(f'network down for over {a.max_outage_min:g} min; stopping; summary -> {out}', flush=True)
            os._exit(3)

    def on_term(signum, frame):  # a stopped run still leaves its summary (in-flight PDFs are not counted as failed)
        _, out = write_summary(stopped=signal.Signals(signum).name)
        print(f'stopped by {signal.Signals(signum).name}; summary -> {out}', flush=True)
        os._exit(0)
    signal.signal(signal.SIGTERM, on_term)
    (STATE / 'done').mkdir(exist_ok=True)
    with cf.ThreadPoolExecutor(a.workers) as ocr_pool, cf.ThreadPoolExecutor(a.dl_workers) as pdf_pool:
        running = {}
        while (todo or running):
            while todo and len(running) < a.dl_workers and time.time() < stop_at and net['down_since'] is None:
                pick = next((x for x in todo if urllib.parse.urlsplit(x['pdf_url']).netloc not in busy_hosts), None)
                if not pick:
                    break
                todo.remove(pick); host = urllib.parse.urlsplit(pick['pdf_url']).netloc; busy_hosts.add(host)
                running[pdf_pool.submit(process, pick, ocr_pool, ask, stop_at, per_pdf)] = (pick, host)
            if not running:
                if net['down_since'] is not None and todo and time.time() < stop_at:
                    time.sleep(15); net_check(); checkpoint(); continue
                break
            done, _ = cf.wait(running, timeout=30, return_when=cf.FIRST_COMPLETED)
            for f in done:
                pick, host = running.pop(f); busy_hosts.discard(host)
                try:
                    f.result(); (STATE / 'done' / pick['id']).write_text('ok'); net['consec'] = 0
                except Exception as e:
                    neterr = is_network_error(e)
                    net['consec'] = net['consec'] + 1 if neterr else 0
                    if neterr and pick['id'] not in net['requeued']:  # put it back once; not a failure, no error sent to the app
                        net['requeued'].add(pick['id']); todo.append(pick); STATS['net_requeued'] += 1
                    else:
                        failures.append({'pdf_url': pick['pdf_url'], 'error': f'{type(e).__name__}: {e}'[:300]})
                        try:
                            api('update_inventory', {'inventory_id': pick['id'], 'error': str(e)[:500]})
                        except Exception:
                            pass
                    if net['consec'] >= a.net_fail_limit and net['down_since'] is None:
                        net['down_since'] = time.time(); net['last_probe'] = 0.0
                        print(f"{net['consec']} network errors in a row: pausing new PDFs and probing once a minute", flush=True)
            el = (time.time() - t0) / 60
            print(f"[{el:5.1f} min] pdfs {STATS['pdfs_done']} | ocr pages {STATS['ocr_pages']} | text pages {STATS['text_pages']} | "
                  f"tokens {STATS['tokens']:,} | flagged {STATS['flagged']} | src-bracket {STATS['source_bracket_pages']} | blank-skip {STATS['blank_skipped']} | failed {len(failures)} | net-requeued {STATS['net_requeued']} | left {len(todo)}"
                  + (' | NETWORK DOWN' if net['down_since'] is not None else ''), flush=True)
            net_check(); checkpoint()
            if time.time() >= stop_at and not running:
                break
    summary, out = write_summary()
    live.unlink(missing_ok=True)
    print(json.dumps({k: v for k, v in summary.items() if k != 'failures'}), f'\nfailures: {len(failures)}  -> {out}')


if __name__ == '__main__':
    main()
