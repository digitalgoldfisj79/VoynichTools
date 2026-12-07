#!/usr/bin/env python3
"""Stage 2a: download the PDFs found by crawl_asfi.py. Skips files already on disk
(resumable); records status per URL in downloads.pkl."""
import pickle, subprocess, sys, time
from pathlib import Path
from urllib.parse import unquote

HERE = Path(__file__).parent
PDFDIR = HERE / 'pdfs'
PDFDIR.mkdir(exist_ok=True)
MAXBYTES = 200 * 1024 * 1024

st = pickle.load(open(HERE / 'crawl.pkl', 'rb'))
dl_ck = HERE / 'downloads.pkl'
dl = pickle.load(open(dl_ck, 'rb')) if dl_ck.exists() else {}
urls = sorted(st['pdfs'])
for i, u in enumerate(urls, 1):
    name = unquote(u.rsplit('/', 1)[1])
    dest = PDFDIR / name
    if u in dl and dl[u]['status'] == 'ok' and dest.exists():
        continue
    tmp = dest.with_suffix('.part')
    r = subprocess.run(['curl', '-sS', '-L', '-m', '300', '--max-filesize', str(MAXBYTES),
                        '-o', str(tmp), '-w', '%{http_code}', u], capture_output=True, text=True)
    code = r.stdout.strip()
    if code == '200' and tmp.exists() and tmp.read_bytes()[:5] == b'%PDF-':
        tmp.rename(dest)
        dl[u] = {'file': name, 'status': 'ok', 'bytes': dest.stat().st_size}
    else:
        if tmp.exists():
            tmp.unlink()
        dl[u] = {'file': name, 'status': f'fail {code} {r.stderr.strip()[:80]}', 'bytes': 0}
    pickle.dump(dl, open(dl_ck, 'wb'))
    print(f'{i}/{len(urls)} {dl[u]["status"]} {dl[u]["bytes"]//1024} KB {name}', flush=True)
    time.sleep(1.0)
ok = [v for v in dl.values() if v['status'] == 'ok']
print(f'DONE ok {len(ok)} / {len(urls)}, {sum(v["bytes"] for v in ok)/1e6:.0f} MB')
