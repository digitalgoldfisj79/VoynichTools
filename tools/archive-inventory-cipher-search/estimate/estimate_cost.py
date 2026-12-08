#!/usr/bin/env python3
"""Estimate what it would cost to OCR every inventory PDF the 100 non-Florence Archivi di Stato publish.

No OCR is run and nothing is spent. Three resumable stages, each pickled per archive in state/:
  crawl   : from each archive's index_url, breadth-first over same-host pages whose link text or path
            suggests finding aids (inventar, strument, ricerca, fondi, patrimonio, pubblicazion, ...),
            max --max-pages pages per archive, ~1 request/second per host. Collects every .pdf link.
  head    : HEAD (or ranged GET) each PDF for its size in bytes.
  sample  : downloads up to --per-archive PDFs per archive (fixed seed, <= --max-mb each) and measures
            page count and scanned pages (pages whose text layer has < 25 characters, as in the Florence pilot).
  report  : per archive, scanned pages per MB from its sample (pooled national rate where it has no sample)
            x total MB of its PDFs -> estimated scanned pages; cost at the measured Florence Haiku rate
            ($2.822 / 2,687 pages = $0.00105 per page) and the bake-off range ($0.0009-$0.0019).
            90% interval by bootstrap over sampled PDFs within archive.
Florence is excluded: it is done (22,905 pages, 4,309 OCR'd, $2.82).
Usage: python3 estimate_cost.py crawl|head|sample|report [--workers 16] [--deadline 540]
       python3 estimate_cost.py probe      # is cultura.gov.it answering right now?
"""
import argparse, concurrent.futures as cf, csv, html, json, os, pickle, random, re, subprocess, sys, tempfile, threading, time
import urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).parent
STATE = HERE / 'state'; STATE.mkdir(exist_ok=True)
OUT = HERE / 'results'; OUT.mkdir(exist_ok=True)
UA = 'InventoryCipherFinder/1.0 (research; polite crawler; contact via github.com/digitalgoldfisj79)'
KEY = re.compile(r'inventar|strument|ricerca|fondi|fondo|patrimonio|pubblicazion|mezzi|corredo|guida|elenc|indic|repertor|catalog|archivi', re.I)
SKIP = re.compile(r'\.(jpg|jpeg|png|gif|zip|doc|docx|xls|xlsx|mp4|mp3)$|/(news|eventi|notizie|bandi|amministrazione-trasparente|privacy|contatti)', re.I)
RATE = 2.822 / 2687
HEAD_CAP = 400
ADMIN = re.compile(r'bando|avvis|prova|modul|domanda|regolament|traspar|privacy|curricul|determin|decret|carta[_ -]?dei|organigram|piano[_ -]|relazione[_ -]annual|esam|programm|calendar|orari|tariff|circolar|convenzion|delibera|nomina|graduator|verbale|contratt|fattur|incaric|concorso|selezion|iscrizion|scuola|lezion|dispens|locandin|brochure|depliant|mostra|evento|news|comunicato|vademecum|informativ|codice[_ -]etico|performance|bilancio', re.I)
INV = re.compile(r'inventar|strument|fondi|fondo|elenc|guida|indic|repertor|regest|catalog|mezzi|corredo|patrimonio', re.I)


def kind(url, meta):
    name = urllib.parse.unquote(url) + ' ' + meta.get('text', '')
    frm = urllib.parse.urlsplit(meta.get('from', '')).path
    if ADMIN.search(name) or ADMIN.search(frm):
        return 'admin'
    return 'inventory' if (INV.search(frm) or INV.search(name)) else 'other'
LOW, HIGH = 0.0009, 0.0019
_last = {}; _lock = threading.Lock()


def polite(host):
    with _lock:
        wait = _last.get(host, 0) + 1.1 - time.time()
        _last[host] = max(time.time(), _last.get(host, 0) + 1.1)
    if wait > 0:
        time.sleep(wait)


def fetch(url, method='GET', timeout=40, rng=None):
    polite(urllib.parse.urlsplit(url).netloc)
    h = {'User-Agent': UA}
    if rng:
        h['Range'] = rng
    req = urllib.request.Request(url, method=method, headers=h)
    return urllib.request.urlopen(req, timeout=timeout)


def links(page, base):
    out = []
    for m in re.finditer(r'<a\b[^>]*href\s*=\s*["\']([^"\']+)["\'][^>]*>(.*?)</a>', page, re.I | re.S):
        try:
            href = urllib.parse.urljoin(base, html.unescape(m.group(1))).split('#')[0]
        except Exception:
            continue
        if href.startswith('http'):
            out.append((href, re.sub(r'<[^>]+>|\s+', ' ', m.group(2)).strip()))
    return out


def load(name, stage):
    p = STATE / f'{stage}_{re.sub(r"[^A-Za-z0-9]+", "_", name)}.pkl'
    return (pickle.loads(p.read_bytes()) if p.exists() else None), p


def save(p, obj):
    tmp = p.with_suffix('.tmp'); tmp.write_bytes(pickle.dumps(obj)); tmp.rename(p)


def archives():
    return json.loads((HERE / 'archives.json').read_text())


def crawl_one(a, max_pages):
    done, p = load(a['name'], 'crawl')
    if done is not None:
        return done
    start = a['index_url']; host = urllib.parse.urlsplit(start).netloc
    seen, queue, pdfs, pages, err = set(), [start], {}, 0, None
    while queue and pages < max_pages:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        try:
            with fetch(url) as r:
                ct = r.headers.get('Content-Type', '')
                final = r.geturl()
                if 'html' not in ct:
                    continue
                body = r.read(3_000_000).decode('utf-8', 'replace')
        except Exception as e:
            err = err or f'{type(e).__name__}: {e}'
            if pages == 0:
                break
            continue
        pages += 1
        fhost = urllib.parse.urlsplit(final).netloc
        for href, text in links(body, final):
            u = urllib.parse.urlsplit(href)
            if u.path.lower().endswith('.pdf'):
                pdfs.setdefault(href, {'text': text[:200], 'from': final})
            elif u.netloc in (host, fhost) and not SKIP.search(u.path) and href not in seen and (KEY.search(u.path) or KEY.search(text)):
                queue.append(href)
    res = {'archive': a['name'], 'pages': pages, 'pdfs': pdfs, 'error': err if pages == 0 else None, 'at': time.time()}
    if pages > 0 or err:
        save(p, res)
    return res


def head_one(a):
    c, _ = load(a['name'], 'crawl')
    if not c or not c['pdfs']:
        return None
    done, p = load(a['name'], 'head')
    sizes = dict(done or {})
    todo = sorted(c['pdfs'])
    if len(todo) > HEAD_CAP:                      # size a fixed random subset; report scales MB up by count
        random.Random(408).shuffle(todo)
        todo = todo[:HEAD_CAP]
    for u in todo:
        if u in sizes:
            continue
        size = None
        try:
            with fetch(u, 'HEAD', timeout=30) as r:
                size = int(r.headers.get('Content-Length') or 0) or None
        except Exception:
            try:
                with fetch(u, rng='bytes=0-0', timeout=30) as r:
                    cr = r.headers.get('Content-Range', '')
                    size = int(cr.split('/')[-1]) if '/' in cr else None
            except Exception:
                size = None
        sizes[u] = size
        save(p, sizes)
    return sizes


def measure(path):
    info = subprocess.run(['pdfinfo', path], capture_output=True, text=True, timeout=120).stdout
    n = int(re.search(r'Pages:\s+(\d+)', info).group(1))
    txt = subprocess.run(['pdftotext', '-layout', path, '-'], capture_output=True, text=True, timeout=600).stdout
    per = txt.split('\f')[:n]
    per += [''] * (n - len(per))
    scanned = sum(1 for t in per if len(re.sub(r'\s', '', t)) < 25)
    return n, scanned


def sample_one(a, k, max_mb):
    sizes, _ = load(a['name'], 'head')
    c, _ = load(a['name'], 'crawl')
    if not sizes:
        return None
    sizes = {u: v for u, v in sizes.items() if kind(u, c['pdfs'].get(u, {})) == 'inventory'}
    done, p = load(a['name'], 'sample')
    got = dict(done or {})
    pool = sorted(u for u, s in sizes.items() if s and s <= max_mb * 1e6)
    random.Random(408).shuffle(pool)
    for u in pool[:k]:
        if u in got:
            continue
        with tempfile.TemporaryDirectory() as td:
            f = os.path.join(td, 'x.pdf')
            try:
                with fetch(u, timeout=300) as r, open(f, 'wb') as fh:
                    while True:
                        b = r.read(1 << 20)
                        if not b:
                            break
                        fh.write(b)
                n, s = measure(f)
                got[u] = {'bytes': os.path.getsize(f), 'pages': n, 'scanned': s}
            except Exception as e:
                got[u] = {'error': f'{type(e).__name__}: {e}'}
        save(p, got)
    return got


def run_stage(fn, workers, deadline, *args):
    t_end = time.time() + deadline
    arch = archives()
    with cf.ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(fn, a, *args): a['name'] for a in arch}
        for f in cf.as_completed(futs):
            try:
                f.result()
            except Exception as e:
                print('ERR', futs[f], e, flush=True)
            if time.time() > t_end:
                print('deadline reached; re-run to resume', flush=True)
                ex.shutdown(wait=False, cancel_futures=True)
                return


def report():
    import statistics
    rows, samp_all = [], []
    for a in archives():
        c, _ = load(a['name'], 'crawl'); h, _ = load(a['name'], 'head'); s, _ = load(a['name'], 'sample')
        kinds = {u: kind(u, m) for u, m in (c or {}).get('pdfs', {}).items()}
        sizes = [v for u, v in (h or {}).items() if v and kinds.get(u) == 'inventory']
        n_inv = sum(1 for k in kinds.values() if k == 'inventory')
        scale = n_inv / len(sizes) if sizes and len(h or {}) >= HEAD_CAP else 1.0
        sizes = [v * scale for v in sizes]
        other_mb = sum(v for u, v in (h or {}).items() if v and kinds.get(u) == 'other') / 1e6
        admin_n = sum(1 for k in kinds.values() if k == 'admin')
        ok = [v for v in (s or {}).values() if 'pages' in v]
        samp_all += [(a['name'], v) for v in ok]
        rows.append({'archive': a['name'], 'region': a['region'], 'index_url': a['index_url'],
                     'crawl_pages': (c or {}).get('pages', 0), 'crawl_error': (c or {}).get('error'),
                     'pdfs_found': len((c or {}).get('pdfs', {})), 'admin_pdfs_excluded': admin_n, 'other_mb': round(other_mb, 1),
                     'pdfs_sized': len(sizes), 'total_mb': round(sum(sizes) / 1e6, 1),
                     'sampled': len(ok), 'sample_pages': sum(v['pages'] for v in ok), 'sample_scanned': sum(v['scanned'] for v in ok),
                     'sample_mb': round(sum(v['bytes'] for v in ok) / 1e6, 1)})
    nat_mb = sum(v['bytes'] for _, v in samp_all) / 1e6 or 1
    nat_rate = sum(v['scanned'] for _, v in samp_all) / nat_mb
    rng = random.Random(408)

    def est(r, pool_by_arch):
        if r['total_mb'] == 0:
            return 0.0
        ok = pool_by_arch.get(r['archive'], [])
        if ok:
            rate = sum(v['scanned'] for v in ok) / (sum(v['bytes'] for v in ok) / 1e6 or 1)
        else:
            rate = nat_rate
        return rate * r['total_mb']

    by = {}
    for n, v in samp_all:
        by.setdefault(n, []).append(v)
    for r in rows:
        r['est_scanned_pages'] = round(est(r, by))
        r['est_scanned_other'] = round(est(dict(r, total_mb=r['other_mb']), by))
    total = sum(r['est_scanned_pages'] for r in rows)
    other_total = sum(r['est_scanned_other'] for r in rows)
    boots = []
    for _ in range(1000):
        bb = {n: [rng.choice(vs) for _ in vs] for n, vs in by.items()}
        boots.append(sum(est(r, bb) for r in rows))
    boots.sort()
    lo, hi = boots[50], boots[949]
    with open(OUT / 'per_archive.csv', 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    with open(OUT / 'pdfs.csv', 'w', newline='') as fh:
        w = csv.writer(fh); w.writerow(['archive', 'pdf_url', 'bytes', 'kind', 'link_text', 'found_on'])
        for a in archives():
            c, _ = load(a['name'], 'crawl'); h, _ = load(a['name'], 'head')
            for u, meta in (c or {}).get('pdfs', {}).items():
                w.writerow([a['name'], u, (h or {}).get(u), kind(u, meta), meta['text'], meta['from']])
    reached = sum(1 for r in rows if r['crawl_pages'] > 0)
    lines = [f"# OCR cost estimate, all Archivi di Stato except Florence ({time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())})", '',
             f"- Archives in list: {len(rows)}; index page reached: {reached}; with ≥1 PDF found: {sum(1 for r in rows if r['pdfs_found'])}",
             f"- PDFs found: {sum(r['pdfs_found'] for r in rows)}; classed as finding-aid/inventory pages: {sum(r['pdfs_sized'] for r in rows)} ({sum(r['total_mb'] for r in rows):,.0f} MB); "
             f"admin documents excluded: {sum(r['admin_pdfs_excluded'] for r in rows)}; unclassed 'other': {sum(r['other_mb'] for r in rows):,.0f} MB",
             f"- Sampled PDFs: {len(samp_all)} ({sum(v['pages'] for _, v in samp_all):,} pages, {sum(v['scanned'] for _, v in samp_all):,} scanned)",
             f"- National scanned pages per MB (sample): {nat_rate:.2f}",
             f"- **Estimated scanned pages to OCR: {total:,.0f}** (90% bootstrap interval {lo:,.0f}–{hi:,.0f}; sampling only, not crawl coverage)",
             f"- **Cost at measured Florence rate ${RATE:.5f}/page: ${total * RATE:,.0f}** (interval ${lo * RATE:,.0f}–${hi * RATE:,.0f}); "
             f"at bake-off range ${LOW}–${HIGH}/page: ${lo * LOW:,.0f}–${hi * HIGH:,.0f}",
             f"- If the unclassed 'other' PDFs are added (rate extrapolated, unsampled): +{other_total:,.0f} scanned pages, +${other_total * RATE:,.0f}",
             '', 'Limits: only PDFs linked within --max-pages finding-aid pages of each site are counted; archives whose index page was not reached '
             'contribute 0; inventories published only in SIAS/SAN portals or as HTML are not counted. Scanned-page rate per MB varies a lot between '
             'archives; archives without a sample use the national rate.']
    (OUT / 'estimate_report.md').write_text('\n'.join(lines) + '\n')
    print('\n'.join(lines))


def probe():
    for u in ['https://www.cultura.gov.it/', 'https://archiviodistatomilano.cultura.gov.it/', 'https://asmo.cultura.gov.it/']:
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': UA}), timeout=20) as r:
                print('OK', r.status, u)
        except Exception as e:
            print('DOWN', u, type(e).__name__, e)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=['probe', 'crawl', 'head', 'sample', 'report'])
    ap.add_argument('--workers', type=int, default=16)
    ap.add_argument('--deadline', type=float, default=540)
    ap.add_argument('--max-pages', type=int, default=60)
    ap.add_argument('--per-archive', type=int, default=4)
    ap.add_argument('--max-mb', type=float, default=150)
    a = ap.parse_args()
    if a.stage == 'probe':
        probe()
    elif a.stage == 'crawl':
        run_stage(crawl_one, a.workers, a.deadline, a.max_pages)
    elif a.stage == 'head':
        run_stage(head_one, a.workers, a.deadline)
    elif a.stage == 'sample':
        run_stage(sample_one, a.workers, a.deadline, a.per_archive, a.max_mb)
    else:
        report()
