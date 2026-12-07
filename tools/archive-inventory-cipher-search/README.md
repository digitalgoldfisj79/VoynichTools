# Archive inventory cipher search

## Purpose

Finds references to ciphers (*cifra*, *zifra* and their variant spellings) in the inventories (finding aids) that Italian State Archives publish online as PDFs, and returns the inventory, the PDF page and the surrounding text so that a person can check each one. It reads the text layer where a PDF has one and OCRs scanned pages.

It was built as a proof of concept on the **Archivio di Stato di Firenze**, following Mark Knowles' proposal on voynich.ninja ([thread 6378](https://www.voynich.ninja/thread-6378.html)).

- **Search page (Florence, collections starting by 1550):** https://claude.ai/artifact/GHqDaTMauSdXBksBETHFve
- **All hits as a table:** [`results/florence_cipher_hits.csv`](results/florence_cipher_hits.csv)

## Two ways to use it

1. **`cipher_scan.py`:** scan PDFs you already have, one file or a whole folder.
2. **`pipeline/`:** crawl an archive's online inventories end to end. It is currently written for Florence's "Inventari on line" pages.

## Inputs

- `cipher_scan.py`: PDF files or folders. Optional `urls.csv` (`file,url,archive,fondo`) so each hit links back to the archive's PDF.
- `pipeline/`: the Florence index page `https://archiviodistatofirenze.cultura.gov.it/asfi/strumenti/inventari-on-line/inventari-tutti`. The crawler keeps collections whose listed dates start by 1550 (`CUTOFF` in `crawl_asfi.py`).

## Outputs

- `hits.csv`: one row per match, with archive, collection, file, PDF page, source (text layer or OCR), OCR confidence, matched word, context and a link to `PDF#page=N`.
- `needs_ocr.csv` (scanner only): scanned pages not yet OCR'd.
- `site/data.json` (pipeline only): a word index for `site/index.html`, the search page. Open `index.html` from a local web server next to `data.json`. The data file is not committed because it is 7.6 MB and can be rebuilt.

## How to run

Dependencies: Python 3.10+, `pypdf`, `poppler-utils` (pdftotext, pdftoppm, pdfinfo), `tesseract-ocr` with the Italian model `tesseract-ocr-ita`, and `curl`.

```bash
# scan PDFs you already have; --tesseract OCRs scanned pages locally (resumable)
python3 cipher_scan.py my_inventories/ --tesseract --urls urls.csv --out results/

# whole archive (Florence); every stage skips finished work, so any stage can be re-run
cd pipeline
python3 crawl_asfi.py          # index page -> collections starting <= 1550 -> PDF links
python3 download.py            # polite download, 1 s gap, 200 MB cap per file
python3 extract.py             # text layer per page
python3 make_ref_vocab.py      # vocabulary from text-layer pages, used by the OCR probe
python3 ocr.py --minutes 60 --workers 4
python3 build.py               # site/data.json and hits.csv
```

`ocr.py` first OCRs three probe pages of each scanned PDF. It OCRs the whole file only if at least 65% of the probe's words (4+ letters) also occur in the archive's own text-layer pages. Otherwise it marks the file as handwritten or a poor scan. Pages are rendered at 3,300 px on the long side and read with Tesseract (`-l ita --psm 6`). Each page is saved to its own file, so an interrupted run loses only the pages in progress.

## Search pattern

`[cz]h?[iy]f{1,2}e?r` plus `crittogra`, matched inside words, so it finds cifra, cifre, cifrato, cifrario, decifrato, zifra, ziffra, zifera, ciffra, cifera, cyfra, zyfra, chiffre, deciferato, ziffratum and similar. Words containing *lucifer*, *crocifer*, *crucifer*, *pacifer*, *vocifer* and *mazzifer* are excluded.

## Results: Florence, 7 December 2026

| | |
|---|---|
| Collections on the index / kept (start by 1550) | 238 / 117 |
| Inventory PDFs linked / downloaded | 206 / 205 |
| Pages | 22,905 |
| With a text layer | 18,596 (81%) |
| Scanned | 4,309 |
| OCR'd when the run was stopped | 1,634 |
| Skipped as handwritten or poor scans | 1,160 pages in 12 files |
| Pages with a cipher-pattern match | 216 (564 matches) |

## Known-answer checks

- **Spellings.** The pattern matches all 9 forms in Mark's list and 9 further variants, including ciffra, cifera, cyfra, zyfra, chiffre and deciferato. Searching for the stems "Zif" and "Cifr" misses 6 of those 9. The excluded words (Lucifero, Crociferi, crucifero, pacifero) do not match.
- **Page links.** Three text-layer hits were re-extracted from their PDF pages, and the word was on each page. One OCR hit was checked by eye on the page image. In `n190_inventario_1.pdf` (Carte Strozziane, serie prima), PDF page 88 is a two-page spread showing filza XXIII, "Cifere di Lorenzo de' Medici con diversi, e Lettere a Cosimo Medici … Sec. XV-XVII".
- **Precision.** In a random 25 hits, 21 referred to ciphers. The other 4 used *cifra* to mean a sum, a monogram or a valuation figure.
- **A known cipher the method cannot reach.** Mark Knowles' 1424 Milanese cipher letters are in Dieci di Balìa. The Responsive inventory entry for unit 7 (dated 1424–1442, plus one item of 1455) gives only date ranges, so no inventory search can find them. This assumes his "number 7" is Responsive 7, which has not been confirmed.

## Limitations

- **An inventory only shows what its compiler recorded.** A box listed by date range only, or not listed at all, cannot be found, and finding nothing says nothing about the boxes.
- **Handwritten inventories are not searched.** The 0.65 real-word threshold was chosen after looking at these 13 files and has not been validated on another archive. One printed inventory (Guardaroba medicea) was probably skipped wrongly, because its probe pages landed on a divider and picture plates.
- **OCR misreads words**, so a misread spelling will not match. Some confidence values on the Carte Strozziane scans are in the 60s and 70s.
- **The date filter comes from parsing the index page.** It let in at least one 20th-century collection (Bueno Caterina) and may have dropped some early ones.
- **The crawler is Florence-specific.** Finding PDFs from an index page should carry over to other archives, but reading each collection's dates will need a parser per archive.
- **Matches that are not about ciphers remain.** Surnames such as Ciferi and Cifferi, and *cifra* in the sense of a sum, monogram or hallmark, still match.
- **No zifra-type spellings were found in Florence.** That fits Florentine usage and is not a test of the tool. Milan or Venice would test it.
- One inventory over 200 MB (`n193_terza_low.pdf`) was not downloaded.
- **Only short extracts are published.** The repository and the search page hold short context extracts around matches and a word index, not the inventories' full text or page images. Follow the links to the archive's own PDFs.

## Licence

MIT. Written with Claude (Anthropic).
