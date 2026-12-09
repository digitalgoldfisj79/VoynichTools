"""Offline tests of the network-outage guard: fake clock, fake PDFs, fake network. Usage: python3 test_netguard.py <scenario>"""
import sys, json, pathlib, tempfile, threading, time as _t, urllib.error
sys.path.insert(0, '/home/user/voynichtools/tools/archive-inventory-cipher-search/ocr_cc')
import run_batch as rb
scenario = sys.argv[1]
class Clock:  # real time plus an offset that sleep() advances, so minute-scale waits take no real time
    off = 0.0
    def __getattr__(self, k): return getattr(_t, k)
    def time(self): return _t.time() + self.off
    def sleep(self, x): self.off += x; _t.sleep(0.001)
rb.time = Clock()
rb.STATE = pathlib.Path(tempfile.mkdtemp()); (rb.STATE / 'runs').mkdir(); (rb.STATE / 'pages').mkdir()
N = 20
rb.register_all = lambda: {f'https://h{i}.example/x.pdf': {'id': f'id{i}', 'status': 'queued', 'archive': 'A'} for i in range(N)}
calls, api_errors, probes = [], [], []
lock = threading.Lock()
state = {'outage': False}
def process(pick, *a):
    with lock:
        calls.append(pick['id']); n = len(calls)
        if scenario == 'outage' and 4 <= n <= 12: state['outage'] = True
    _t.sleep(0.01)
    if scenario == 'reset_site' and pick['id'] == 'id5':
        raise RuntimeError('URLError: <urlopen error [Errno 104] Connection reset by peer>')
    if scenario == 'http404' and pick['id'] in ('id1', 'id2', 'id3', 'id4'):
        raise urllib.error.HTTPError(pick['pdf_url'], 404, 'Not Found', None, None)
    if scenario == 'permanent' and len(calls) > 2 or state['outage']:
        raise urllib.error.URLError('[Errno -3] Temporary failure in name resolution')
    rb.STATS['pdfs_done'] += 1
rb.process = process
rb.api = lambda action, body: api_errors.append(body) if 'error' in body else {}
def network_ok():
    probes.append(1)
    if scenario == 'outage' and len(probes) >= 3: state['outage'] = False; return True
    return False
rb.network_ok = network_ok
sys.argv = ['run_batch.py', '--hours', '5', '--workers', '4', '--max-outage-min', '30']
try:
    rb.main()
finally:
    runs = sorted(p.name for p in (rb.STATE / 'runs').iterdir())
    summ = [json.load(open(rb.STATE / 'runs' / r)) for r in runs if not r.endswith('_live.json')]
    s = summ[-1] if summ else {}
    print(f"RESULT {scenario}: done={len(list((rb.STATE / 'done').iterdir()))}/{N} failures={len(s.get('failures', []))} "
          f"net_requeued={s.get('net_requeued')} app_error_calls={len(api_errors)} probes={len(probes)} stopped={s.get('stopped')} runs={runs}")
