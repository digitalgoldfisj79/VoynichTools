#!/usr/bin/env python3
"""Stage 3: OCR image-only pages with Tesseract (ita), N workers, earliest fonds first,
stops starting new pages after --minutes. One file per page in ocr/<file>/<page>.json
({"text","conf"}), written atomically, so any interruption loses at most the pages in flight."""
import argparse, json, pickle, subprocess, tempfile, time
from multiprocessing import Pool
from pathlib import Path

HERE = Path(__file__).parent
PDFDIR, PAGES, OCR = HERE / 'pdfs', HERE / 'pages', HERE / 'ocr'


def ocr_one(job):
    fname, page = job
    dest = OCR / fname / f'{page}.json'
    if dest.exists():
        return job, 'skip'
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(['pdftoppm', '-f', str(page), '-l', str(page), '-scale-to', '3300', '-gray', '-png',
                        str(PDFDIR / fname), f'{td}/p'], capture_output=True)
        imgs = list(Path(td).glob('p*.png'))
        if not imgs:
            res = {'text': '', 'conf': -1}
        else:
            subprocess.run(['tesseract', str(imgs[0]), f'{td}/o', '-l', 'ita', '--psm', '6', 'tsv'],
                           capture_output=True)
            lines, confs = {}, []
            tsv = Path(f'{td}/o.tsv')
            for row in (tsv.read_text(encoding='utf-8', errors='replace').splitlines()[1:] if tsv.exists() else []):
                c = row.split('\t')
                if len(c) == 12 and c[0] == '5' and c[11].strip():
                    lines.setdefault((int(c[2]), int(c[3]), int(c[4])), []).append(c[11])
                    try:
                        confs.append(float(c[10]))
                    except ValueError:
                        pass
            text = '\n'.join(' '.join(w) for _, w in sorted(lines.items()))
            res = {'text': text, 'conf': round(sum(confs) / len(confs), 1) if confs else -1}
    tmp = dest.with_suffix('.tmp')
    tmp.write_text(json.dumps(res, ensure_ascii=False), encoding='utf-8')
    tmp.rename(dest)
    return job, res['conf']


def words(r):
    return len(r['text'].split())


def load(f, p):
    d = OCR / f / f'{p}.json'
    return json.loads(d.read_text(encoding='utf-8')) if d.exists() else None


def run(jobs, workers, deadline, fn=None):
    fn = fn or ocr_one
    done = 0
    with Pool(workers) as pool:
        it = iter(jobs)
        pending = []

        def feed():
            for job in it:
                pending.append(pool.apply_async(fn, (job,)))
                if len(pending) >= workers * 2 or time.time() > deadline:
                    return
        feed()
        while pending:
            pending.pop(0).get()
            done += 1
            if time.time() < deadline:
                feed()
    return done


def tess(img):
    import tempfile as _t
    with _t.TemporaryDirectory() as td:
        subprocess.run(['tesseract', str(img), f'{td}/o', '-l', 'ita', '--psm', '6', 'tsv'], capture_output=True)
        lines, confs = {}, []
        tsv = Path(f'{td}/o.tsv')
        for row in (tsv.read_text(encoding='utf-8', errors='replace').splitlines()[1:] if tsv.exists() else []):
            c = row.split('\t')
            if len(c) == 12 and c[0] == '5' and c[11].strip():
                lines.setdefault((int(c[2]), int(c[3]), int(c[4])), []).append(c[11])
                try:
                    confs.append(float(c[10]))
                except ValueError:
                    pass
    return {'text': '\n'.join(' '.join(w) for _, w in sorted(lines.items())),
            'conf': round(sum(confs) / len(confs), 1) if confs else -1}


def ocr_chunk(job):
    """job = (fname, first, last): render the run once, OCR each page, write atomically."""
    fname, a, b = job
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(['pdftoppm', '-f', str(a), '-l', str(b), '-scale-to', '3300', '-gray', '-png',
                        str(PDFDIR / fname), f'{td}/p'], capture_output=True)
        imgs = {int(p.stem.rsplit('-', 1)[1]): p for p in Path(td).glob('p-*.png')}
        for page in range(a, b + 1):
            dest = OCR / fname / f'{page}.json'
            if dest.exists():
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            res = tess(imgs[page]) if page in imgs else {'text': '', 'conf': -1}
            tmp = dest.with_suffix('.tmp')
            tmp.write_text(json.dumps(res, ensure_ascii=False), encoding='utf-8')
            tmp.rename(dest)
    return job


def runs(pages, maxlen=10):
    out, cur = [], []
    for p in sorted(pages):
        if cur and (p != cur[-1] + 1 or len(cur) >= maxlen):
            out.append((cur[0], cur[-1])); cur = []
        cur.append(p)
    if cur:
        out.append((cur[0], cur[-1]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--minutes', type=float, default=8)
    ap.add_argument('--workers', type=int, default=2)
    ap.add_argument('--min-real', type=float, default=0.65)
    a = ap.parse_args()
    deadline = time.time() + a.minutes * 60
    st = pickle.load(open(HERE / 'crawl.pkl', 'rb'))
    dl = pickle.load(open(HERE / 'downloads.pkl', 'rb'))
    start_of = {f['name']: f['start'] for f in st['fonds']}
    prio = {}
    for url, names in st['pdfs'].items():
        if url in dl and dl[url]['status'] == 'ok':
            prio[dl[url]['file']] = min(start_of.get(n) or 9999 for n in names)
    files = {}
    for pj in PAGES.glob('*.json'):
        img = json.loads(pj.read_text(encoding='utf-8'))['image']
        if img:
            files[pj.name[:-5]] = img
    order = sorted(files, key=lambda f: (prio.get(f, 9999), f))

    # phase A: probe 3 pages per file (at 25/50/75% of its image pages)
    probes = {}
    for f in order:
        img = files[f]
        probes[f] = sorted({img[int(len(img) * q)] for q in (0.25, 0.5, 0.75)})
    n = run([(f, p) for f in order for p in probes[f] if not (OCR / f / f'{p}.json').exists()],
            a.workers, deadline)
    print(f'probe pages OCR\'d: {n}', flush=True)

    # Verdict = share of 4+-letter OCR words that also occur in the archive's own text-layer pages
    # (ref_vocab.json). Tesseract confidence alone did not separate typed photos (n214, ~51)
    # from handwriting (~47-51). Threshold 0.65 was set after looking at 13 files: not validated.
    import re as _re
    ref = set(json.load(open(HERE / 'ref_vocab.json', encoding='utf-8')))
    tok = _re.compile(r'[a-zà-ÿ]{4,30}')
    verdict = {}
    for f in order:
        rs = [load(f, p) for p in probes[f]]
        if any(r is None for r in rs):
            verdict[f] = 'pending'; continue
        toks = [w for r in rs for w in tok.findall(r['text'].lower())]
        if len(toks) < 30:
            verdict[f] = 'sparse' if all(r['conf'] >= 60 or words(r) < 20 for r in rs) else 'skip_realword_0.00'
            continue
        rate = sum(w in ref for w in toks) / len(toks)
        verdict[f] = 'ocr' if rate >= a.min_real else f'skip_realword_{rate:.2f}'
    (OCR / '_verdicts.json').write_text(json.dumps(verdict, indent=1))

    # phase B: full OCR of files that passed, earliest fonds first
    jobs = [(f, a_, b_) for f in order if verdict[f] in ('ocr', 'sparse')
            for a_, b_ in runs([p for p in files[f] if not (OCR / f / f'{p}.json').exists()])]
    print(f'chunks queued: {len(jobs)}; files skipped as low-confidence: '
          f'{sum(1 for v in verdict.values() if v.startswith("skip"))}', flush=True)
    before = sum(1 for _ in OCR.glob('*/*.json'))
    n = run(jobs, a.workers, deadline, ocr_chunk)
    after = sum(1 for _ in OCR.glob('*/*.json'))
    print(f'chunks done: {n}/{len(jobs)}; pages OCR\'d this run: {after - before}', flush=True)


if __name__ == '__main__':
    main()
