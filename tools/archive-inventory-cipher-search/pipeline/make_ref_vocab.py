#!/usr/bin/env python3
"""Build ref_vocab.json (words of 4+ letters seen in text-layer pages) used by ocr.py's probe."""
import glob, json, re
from pathlib import Path
HERE = Path(__file__).parent
TOK = re.compile(r'[a-z\u00e0-\u00ff]{4,30}')
v = set()
for p in glob.glob(str(HERE / 'pages' / '*.json')):
    for t in json.load(open(p, encoding='utf-8'))['text'].values():
        v.update(TOK.findall(t.lower()))
json.dump(sorted(v), open(HERE / 'ref_vocab.json', 'w', encoding='utf-8'), ensure_ascii=False)
print(len(v), 'words')
