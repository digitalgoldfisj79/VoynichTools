#!/usr/bin/env python3
"""Stage 4: build the search index for the toy page.
Ships a word index (vocabulary -> pages) plus short context snippets for cipher-term hits only,
not the full inventory text. Output: ../site/data.json, ../site/stats.json, hits.csv."""
import csv, gzip, json, pickle, re
from pathlib import Path

HERE = Path(__file__).parent
PAGES, OCR, SITE = HERE / 'pages', HERE / 'ocr', HERE.parent / 'site'  # data.json goes beside site/index.html
SITE.mkdir(exist_ok=True)
CIPHER = re.compile(r'[cz]h?[iy]f{1,2}e?r', re.I)
OTHER = re.compile(r'crittogra', re.I)
STOP = re.compile(r'(?:lu|cro|cru|pa|vo)cifer|mazzifer', re.I)
TOK = re.compile(r'[a-zà-ÿ]{3,30}')
CTX = 150


def word_at(t, a, b):
    while a > 0 and t[a - 1].isalpha():
        a -= 1
    while b < len(t) and t[b].isalpha():
        b += 1
    return t[a:b]


st = pickle.load(open(HERE / 'crawl.pkl', 'rb'))
dl = pickle.load(open(HERE / 'downloads.pkl', 'rb'))
start_of = {f['name']: f['start'] for f in st['fonds']}
docs, file2doc = [], {}
for url, names in sorted(st['pdfs'].items()):
    d = dl.get(url)
    if not d or d['status'] != 'ok':
        continue
    file2doc[d['file']] = len(docs)
    docs.append({'file': d['file'], 'url': url, 'fonds': names,
                 'start': min((start_of.get(n) or 9999) for n in names)})

page_doc, page_no, page_src, page_conf = [], [], [], []
vocab = {}
hits = []
for di, doc in enumerate(docs):
    pj = PAGES / (doc['file'] + '.json')
    if not pj.exists():
        doc.update(pages=0, text_pages=0, image_pages=0, ocr_pages=0); continue
    P = json.loads(pj.read_text(encoding='utf-8'))
    doc.update(pages=P['n'], text_pages=len(P['text']), image_pages=len(P['image']), ocr_pages=0)
    entries = [(int(p), 'T', -1, t) for p, t in P['text'].items()]
    confs = []
    for p in P['image']:
        oj = OCR / doc['file'] / f'{p}.json'
        if oj.exists():
            o = json.loads(oj.read_text(encoding='utf-8'))
            entries.append((p, 'O', o['conf'], o['text']))
            confs.append(o['conf'])
    doc['ocr_pages'] = len(confs)
    doc['ocr_conf'] = round(sum(confs) / len(confs), 1) if confs else None
    for p, src, conf, t in sorted(entries):
        gid = len(page_doc)
        page_doc.append(di); page_no.append(p); page_src.append(src); page_conf.append(conf)
        for w in set(TOK.findall(t.lower())):
            vocab.setdefault(w, []).append(gid)
        for rx in (CIPHER, OTHER):
            for m in rx.finditer(t):
                w = word_at(t, m.start(), m.end())
                if STOP.search(w):
                    continue
                ctx = ' '.join(t[max(0, m.start() - CTX): m.end() + CTX].split())
                hits.append({'g': gid, 'w': w, 'c': ctx})

# delta-encode postings
words = sorted(vocab)
post = []
for w in words:
    ps = vocab[w]; prev = 0; enc = []
    for x in ps:
        enc.append(x - prev); prev = x
    post.append(enc)

verd_p = OCR / '_verdicts.json'
verd = json.loads(verd_p.read_text()) if verd_p.exists() else {}
for d in docs:
    v = verd.get(d['file'])
    if not d.get('image_pages'):
        d['ocr_status'] = 'not needed'
    elif v is None or v == 'pending':
        d['ocr_status'] = 'not yet OCR\'d'
    elif v.startswith('skip_'):
        d['ocr_status'] = f"skipped: only {float(v.rsplit('_',1)[1]):.0%} real words in probe OCR (handwritten or poor scan)"
    elif d['ocr_pages'] < d['image_pages']:
        d['ocr_status'] = f"partly OCR'd ({d['ocr_pages']}/{d['image_pages']})"
    else:
        d['ocr_status'] = f"OCR'd, mean confidence {d.get('ocr_conf')}"

data = {'docs': docs, 'pd': page_doc, 'pn': page_no, 'ps': ''.join(page_src), 'pc': page_conf,
        'words': words, 'post': post, 'hits': hits}

stats = {
    'fonds_index_entries': len(st['fonds']),
    'fonds_kept': sum(1 for f in st['fonds'] if f['start'] is not None and f['start'] <= 1550),
    'pdfs_linked': len(st['pdfs']),
    'pdfs_downloaded': len(docs),
    'pages_total': sum(d.get('pages', 0) for d in docs),
    'pages_text_layer': sum(d.get('text_pages', 0) for d in docs),
    'pages_image': sum(d.get('image_pages', 0) for d in docs),
    'pages_ocr_done': sum(d.get('ocr_pages', 0) for d in docs),
    'searchable_pages': len(page_doc),
    'vocab': len(words), 'cipher_hits': len(hits),
    'cipher_hit_pages': len({h['g'] for h in hits}),
    
}
import datetime
stats['built'] = datetime.date.today().isoformat()
stats['source'] = 'archiviodistatofirenze.cultura.gov.it, inventari on line'
data['stats'] = stats
raw = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
(SITE / 'data.json').write_bytes(raw)
(SITE / 'stats.json').write_text(json.dumps(stats, indent=1))
with open(HERE / 'hits.csv', 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f)
    w.writerow(['file', 'fonds', 'page', 'source', 'ocr_conf', 'word', 'context', 'link'])
    for h in hits:
        d = docs[page_doc[h['g']]]
        w.writerow([d['file'], '; '.join(d['fonds']), page_no[h['g']], page_src[h['g']],
                    page_conf[h['g']], h['w'], h['c'], f"{d['url']}#page={page_no[h['g']]}"])
print(json.dumps(stats, indent=1))
