#!/usr/bin/env python3
"""Stage 1: parse the ASFi inventory index, keep fonds starting <= CUTOFF,
crawl their pages for inventory PDFs. Checkpointed in crawl.pkl (resumable)."""
import html, pickle, re, subprocess, sys, time
from pathlib import Path

BASE = 'https://archiviodistatofirenze.cultura.gov.it'
INDEX = BASE + '/asfi/strumenti/inventari-on-line/inventari-tutti'
CUTOFF = 1550
HERE = Path(__file__).parent
CK = HERE / 'crawl.pkl'
ROMAN = {'X': 10, 'XI': 11, 'XII': 12, 'XIII': 13, 'XIV': 14, 'XV': 15, 'XVI': 16,
         'XVII': 17, 'XVIII': 18, 'XIX': 19, 'XX': 20, 'XXI': 21}


def get(url):
    r = subprocess.run(['curl', '-sS', '-L', '-m', '60', url], capture_output=True)
    return r.stdout.decode('utf-8', 'replace')


UNITS = re.compile(r'unit[àa]|filz|registr|bust|pezz|fascicol|pergamen|faldon|volum|cart(e|a) |inserti|nn\.|n\. ', re.I)


def start_year(segments):
    ys = []
    for seg in segments:
        if UNITS.search(seg) and not re.search(r'sec', seg, re.I):
            continue                      # a size line ("1392 filze"), not a date line
        ys += [int(y) for y in re.findall(r'\b(1[0-9]{3})\b', seg)]
        for grp in re.findall(r'sec(?:c\.|olo|oli|\.)\s*((?:[XIV]+\s*(?:[-\u2013,e]|\s)\s*)*[XIV]+)', seg, re.I):
            for r in re.findall(r'[XIV]+', grp):
                if r in ROMAN:
                    ys.append((ROMAN[r] - 1) * 100)
        for r in re.findall(r'\b([XIV]+)\s+secolo', seg):
            if r in ROMAN:
                ys.append((ROMAN[r] - 1) * 100)
    return min(ys) if ys else None


def strip_tags(s):
    return html.unescape(re.sub(r'<[^>]+>', ' ', s))


def main():
    st = pickle.load(open(CK, 'rb')) if CK.exists() else {'fonds': None, 'pages': {}}
    if st['fonds'] is None:
        idx = get(INDEX)
        fonds = []
        last_name = None
        for p in re.findall(r'<p>(.*?)</p>', idx, re.S):
            m = re.search(r'<a [^>]*href="([^"]+)"[^>]*>(.*?)</a>', p, re.S)
            rest = re.sub(r'<a [^>]*>.*?</a>', '', p, flags=re.S)
            segs = [' '.join(strip_tags(x).split()) for x in re.split(r'<br\s*/?>', rest)]
            segs = [x for x in segs if x]
            body = ' | '.join(segs)
            if m:
                href = html.unescape(m.group(1)).split('#')[0]
                if '/inventari-on-line/' not in href:
                    continue
                url = href if href.startswith('http') else BASE + href
                last_name = ' '.join(strip_tags(m.group(2)).split())
                fonds.append({'name': last_name, 'url': url, 'dates': body[:300], 'segs': segs})
            elif last_name and fonds:   # continuation paragraph (Serie II ...) of previous fonds
                fonds[-1]['dates'] += ' || ' + body[:200]
                fonds[-1]['segs'] += segs
        for f in fonds:
            f['start'] = start_year(f['segs'])
        st['fonds'] = fonds
        pickle.dump(st, open(CK, 'wb'))
    fonds = st['fonds']
    keep = [f for f in fonds if f['start'] is not None and f['start'] <= CUTOFF]
    nodate = [f for f in fonds if f['start'] is None]
    pages = sorted({f['url'] for f in keep})
    print(f'index entries {len(fonds)}; start<= {CUTOFF}: {len(keep)}; no date parsed: {len(nodate)}; '
          f'distinct fonds pages to crawl: {len(pages)}')
    for i, u in enumerate(pages, 1):
        if u in st['pages']:
            continue
        h = get(u)
        pdfs = sorted({html.unescape(x) for x in re.findall(r'href="([^"]+\.pdf)"', h, re.I)})
        pdfs = [x if x.startswith('http') else BASE + x for x in pdfs]
        st['pages'][u] = pdfs
        pickle.dump(st, open(CK, 'wb'))
        time.sleep(1.2)
        if i % 20 == 0:
            print(f'  crawled {i}/{len(pages)}', flush=True)
    allpdf = {}
    for f in keep:
        for p in st['pages'].get(f['url'], []):
            allpdf.setdefault(p, set()).add(f['name'])
    print(f'distinct PDFs linked from kept fonds pages: {len(allpdf)}')
    st['pdfs'] = {k: sorted(v) for k, v in allpdf.items()}
    st['nodate'] = nodate
    pickle.dump(st, open(CK, 'wb'))


if __name__ == '__main__':
    sys.exit(main())
