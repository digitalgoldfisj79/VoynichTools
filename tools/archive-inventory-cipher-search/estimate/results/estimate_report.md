# OCR cost estimate, all Archivi di Stato except Florence (2026-12-08 07:06 UTC)

- Archives in list: 100; index page reached: 93; with ≥1 PDF found: 90
- PDFs found: 11814; classed as finding-aid/inventory pages: 8321 (30,955 MB); admin documents excluded: 1073; unclassed 'other': 3,775 MB
- Sampled PDFs: 302 (23,695 pages, 2,581 scanned)
- National scanned pages per MB (sample): 1.99
- **Estimated scanned pages to OCR: 91,163** (90% bootstrap interval 48,634–103,781; sampling only, not crawl coverage)
- **Cost at measured Florence rate $0.00105/page: $96** (interval $51–$109); at bake-off range $0.0009–$0.0019/page: $44–$197
- If the unclassed 'other' PDFs are added (rate extrapolated, unsampled): +6,506 scanned pages, +$7

Limits: only PDFs linked within --max-pages finding-aid pages of each site are counted; archives whose index page was not reached contribute 0; inventories published only in SIAS/SAN portals or as HTML are not counted. Scanned-page rate per MB varies a lot between archives; archives without a sample use the national rate.

## Checks added 2026-12-08 07:10 UTC
- Validation on Florence (known answer: 205 PDFs, 2,062 MB, 4,309 scanned pages): the same 4-PDF bytes-ratio estimator, 5,000 draws, gave median 676, 5–95% 0–40,702, mean 5,082; within ×2 of truth in 22% of draws. Per-archive estimates are unreliable; the national sum is less noisy but its bootstrap interval above understates the error.
- Upper bound, every page of every inventory-class PDF OCR'd (born-digital included): 18.2 pages/MB × 30,955 MB ≈ 564,887 pages ≈ $593.
- Largest estimated contributors: Milano 44,549; Oristano 13,158; Siracusa 5,356; Brescia 4,545; Lucca 3,547.
- Not reached (7): Ascoli Piceno, Cuneo, Massa, Reggio Calabria, Terni, Varese, Venezia (connection resets or DNS failure). Venezia keeps nearly all finding aids in its moreveneto system as images, which this crawl cannot count.
- Crawl hit the 60-page cap in 45 archives, so PDF counts there are lower bounds. Oristano's 2,008 PDFs are mostly digitised notarial index volumes; PDF sizes there and in Palermo were measured on a random 400 and scaled.
