# ocr_cc 20-page test — results log

## RETRACTED / CAVEATED FINDINGS
- (none retracted yet)
- CAVEAT (scorer leak): run 1, page hw05 output contains the editorial bracket `[row 1, no number]`.
  The prompt forbids this, but the scorer's `ED` regex does not match it, so the scorer reported
  "editorial brackets []". So run 1 PASSED by the script but not by the pre-registered intent
  ("0 editorial brackets"). Run 2 had no non-`[?]` brackets.

## Pre-registration (from score_test.py docstring, 2026-12-08; no separate RESULTS file exists on the branch)
- Source: VoynichTools @ add-archive-inventory-cipher-search, commit 631cfd4.
  The branch is not in multi-agent-environment or Voynichdecomp.
- PASS = cipher forms 9/9 AND 0 false forms on tn pages AND 0 editorial brackets AND
  handwritten mean overlap >= 0.80
- FALSIFY = any of those criteria not met

## Run 1 — 2026-12-08 (`claude -p --model haiku` → claude-haiku-5-5, CLI 2.1.339, 4 workers, 57 s wall)
| metric | result | criterion | met |
|---|---|---|---|
| cipher forms | 9/9 | 9/9 | yes |
| false forms on tn01–04 | 0 | 0 | yes |
| editorial brackets (scorer regex) | [] | 0 | yes by script; NO by intent (hw05) |
| handwritten mean overlap | 0.86 | >= 0.80 | yes |
| tokens/page | mean 6,860 (5,590–8,903) | — | — |
Script verdict: PASS.

## Run 2 — bounding/stability rerun, same settings
| metric | result |
|---|---|
| cipher forms | 9/9 |
| false forms (tn) | 0 |
| brackets other than [?] (all, not just regex) | none |
| handwritten mean overlap | 0.86 |
| tokens/page | mean 7,047 (5,590–8,861) |
Script verdict: PASS.

## Per-page handwritten overlap (run1 / run2) and run1-vs-run2 Jaccard
hw01 .76/.75 J.67 · hw02 .95/.95 J.90 · hw03 .91/.88 J.78 · hw04 .72/.69 J.80 · hw05 .90/.95 J.82 ·
hw06 .79/.78 J.79 · hw07 .94/.92 J.91 · hw08 .70/.73 J.68 · hw09 1.00/1.00 J1.00 · hw10 .94/.97 J.89
Typed pages (ct, tn): overlap 0.96–1.00; J 0.97–1.00.

## What the test does NOT measure
- "Overlap" = |run ∩ ref| / |run| over 4+ letter word types. The ref is the earlier **API Haiku output**,
  not a human gold transcription. So this measures agreement between two model outputs, not accuracy.
  The API model version behind `api_haiku_text` is not recorded in reference.json.
- Cipher scoring uses min(found, gold), so extra cipher forms on ct pages would not be penalised.
  None occurred in either run (checked per page).
- 9 gold cipher tokens on 6 pages, and 4 no-hit pages: very small n.
- Handwritten pages are unstable run to run (Jaccard 0.67–0.68 on hw01 and hw08).

P(survives 60d) — "the Claude Code route matches the API route on cipher-term recall for typed pages": 80%.
P(survives 60d) — "handwritten OCR is accurate" (not tested here; only agreement with another model): no estimate.

## Files
- `out_run1/images/*.json`, `out_run2/images/*.json`: raw OCR output of the two runs.
  To rescore run 1 with the unchanged scorer, copy `out_run1` to `out`, then run `python3 score_test.py`.
- `verify_runs.py`: per-page check. `python3 verify_runs.py . out_run1 out_run2`
