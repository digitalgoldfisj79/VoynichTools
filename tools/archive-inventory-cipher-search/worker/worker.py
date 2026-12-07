#!/usr/bin/env python3
"""Inventory Cipher Finder - external worker.

Claims `process_inventory` jobs from the app's worker-api, downloads the inventory PDF,
reads the text layer page by page, and OCRs image-only pages with Claude Haiku 5.5 via
OpenRouter (one single-page PDF per call, exact-transcription prompt). Writes pages back
through the API. Stops claiming new work after --minutes, or when the daily OCR budget
is spent.

Env: WORKER_API_URL (e.g. https://<app>/api/public/worker), WORKER_TOKEN, OPENROUTER_API_KEY.
Needs: poppler-utils (pdfinfo, pdftotext), qpdf, curl, Python 3.10+.
"""
import argparse, base64, json, os, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

MODEL = 'anthropic/claude-haiku-5.5'
PROMPT = ("Transcribe all the text on this page exactly as it is written. Keep the original spelling, "
          "capitalisation, abbreviations, punctuation, numbers and line breaks. Do not correct, modernise, "
          "expand, translate or summarise anything, and do not add any commentary. "
          "Write [?] for a word you cannot read. Output only the transcription.")
MIN_CHARS = 25            # fewer text-layer characters than this = image-only page
MAX_BYTES = 400 * 1024 * 1024
UA = 'InventoryCipherFinder/0.1 (research; contact via voynich.ninja)'


def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


# ---------- app API (adapted to the deployed worker-api) ----------
def api(action, payload=None):
    req = urllib.request.Request(
        os.environ['WORKER_API_URL'].rstrip('/') + '/' + action,
        data=json.dumps(payload or {}).encode(),
        headers={'Authorization': f"Bearer {os.environ['WORKER_TOKEN']}", 'Content-Type': 'application/json'},
        method='POST')
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode() or '{}')


# ---------- PDF handling ----------
def download(url, dest):
    r = subprocess.run(['curl', '-sS', '-L', '-A', UA, '-m', '900', '--max-filesize', str(MAX_BYTES),
                        '-o', str(dest), '-w', '%{http_code}', url], capture_output=True, text=True)
    if r.stdout.strip() != '200' or not dest.exists() or dest.read_bytes()[:5] != b'%PDF-':
        raise RuntimeError(f'download failed: HTTP {r.stdout.strip()} {r.stderr.strip()[:200]}')
    return dest.stat().st_size


def page_count(pdf):
    out = subprocess.run(['pdfinfo', str(pdf)], capture_output=True, text=True).stdout
    for line in out.splitlines():
        if line.startswith('Pages:'):
            return int(line.split()[-1])
    raise RuntimeError('pdfinfo could not read page count')


def text_layer(pdf):
    out = subprocess.run(['pdftotext', '-enc', 'UTF-8', str(pdf), '-'], capture_output=True).stdout
    pages = out.decode('utf-8', 'replace').split('\f')
    return pages


def one_page_pdf(pdf, n, dest):
    subprocess.run(['qpdf', str(pdf), '--pages', str(pdf), str(n), '--', str(dest)], check=True, capture_output=True)
    return dest


# ---------- OCR ----------
def ocr(page_pdf):
    b64 = base64.b64encode(Path(page_pdf).read_bytes()).decode()
    body = {'model': MODEL, 'temperature': 0, 'max_tokens': 6000, 'usage': {'include': True},
            'messages': [{'role': 'user', 'content': [
                {'type': 'text', 'text': PROMPT},
                {'type': 'file', 'file': {'filename': 'page.pdf', 'file_data': f'data:application/pdf;base64,{b64}'}}]}],
            'plugins': [{'id': 'file-parser', 'pdf': {'engine': 'native'}}]}
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request('https://openrouter.ai/api/v1/chat/completions', data=json.dumps(body).encode(),
                                         headers={'Authorization': f"Bearer {os.environ['OPENROUTER_API_KEY']}",
                                                  'Content-Type': 'application/json', 'X-Title': 'inventory-cipher-finder'})
            with urllib.request.urlopen(req, timeout=180) as r:
                resp = json.loads(r.read().decode())
            return resp['choices'][0]['message'].get('content') or '', float((resp.get('usage') or {}).get('cost') or 0)
        except Exception as e:
            last = e
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f'OCR failed: {last}')


# ---------- one job ----------
def process(job, deadline):
    p = job.get('payload') or {}
    inv_id, url = p['inventory_id'], p['pdf_url']
    done = set(int(x) for x in (p.get('done_pages') or []))      # pages finished by an earlier run
    with tempfile.TemporaryDirectory() as td:
        pdf = Path(td) / 'inv.pdf'
        api('update_inventory', {'inventory_id': inv_id, 'status': 'splitting'})
        size = download(url, pdf)
        n = page_count(pdf)
        layer = text_layer(pdf)
        text_rows, image_pages = [], []
        for i in range(1, n + 1):
            t = layer[i - 1] if i - 1 < len(layer) else ''
            if len(t.strip()) >= MIN_CHARS:
                if i not in done:
                    text_rows.append({'page_no': i, 'text': t, 'source': 'text_layer'})
            else:
                image_pages.append(i)
        api('update_inventory', {'inventory_id': inv_id, 'page_count': n, 'file_size': size,
                                 'text_layer_pages': n - len(image_pages), 'scanned_pages': len(image_pages),
                                 'status': 'ocr' if image_pages else 'done'})
        for k in range(0, len(text_rows), 50):
            api('put_pages', {'inventory_id': inv_id, 'pages': text_rows[k:k + 50]})
        todo = [i for i in image_pages if i not in done]
        log(f'inventory {inv_id}: {n} pages, {n - len(image_pages)} text layer, {len(image_pages)} scanned, '
            f'{len(todo)} still to OCR, {size // 1024} KB')
        finished = set(done) | {r['page_no'] for r in text_rows} | {i for i in range(1, n + 1) if i not in image_pages}
        for i in todo:
            stop = None
            if time.time() > deadline:
                stop = 'time limit reached'
            elif float(api('budget').get('remaining_usd', 0)) <= 0:
                stop = 'daily OCR budget spent'
            if stop:
                # hand the rest back to the queue, remembering what is finished
                api('enqueue', {'kind': 'process_inventory',
                                'payloads': [{'inventory_id': inv_id, 'pdf_url': url, 'done_pages': sorted(finished)}]})
                return ('budget' if 'budget' in stop else 'done'), f'{stop}; re-queued with {len(todo) - todo.index(i)} pages left'
            one = one_page_pdf(pdf, i, Path(td) / f'p{i}.pdf')
            text, cost = ocr(one)
            api('put_pages', {'inventory_id': inv_id, 'pages': [{'page_no': i, 'text': text, 'source': 'ocr',
                                                                 'model': MODEL, 'cost_usd': cost}]})
            if cost:
                api('record_cost', {'amount_usd': round(cost, 6)})
            finished.add(i)
    return 'done', None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--minutes', type=float, default=300)
    a = ap.parse_args()
    deadline = time.time() + a.minutes * 60
    for k in ('WORKER_API_URL', 'WORKER_TOKEN', 'OPENROUTER_API_KEY'):
        if not os.environ.get(k):
            sys.exit(f'missing env {k}')
    while time.time() < deadline:
        job = api('claim', {'kind': 'process_inventory'}).get('job')
        if not job:
            log('no queued jobs'); break
        log('claimed', job.get('id'), (job.get('payload') or {}).get('pdf_url'))
        try:
            status, msg = process(job, deadline)
        except Exception as e:
            status, msg = 'error', str(e)[:500]
        api('complete', {'job_id': job['id'], 'status': 'error' if status == 'error' else 'done',
                         **({'error': msg} if msg else {})})
        log('job', job['id'], status, msg or '')
        if status == 'budget':
            log('daily OCR budget spent: stopping this run'); break


if __name__ == '__main__':
    main()
