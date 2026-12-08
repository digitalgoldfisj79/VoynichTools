## 2026-12-08 07:15 UTC — PRE-REGISTRATION: Haiku subagents (Claude subscription) as OCR route "S1"
- Route: Claude Code subagents, model=haiku, each reads page JPEGs (same 20 bake-off images, long side 2000 px) with the Read tool and writes the transcription to a file. Fixed prompt = bake-off PROMPT verbatim + "write only the transcription". 5 agents × 4 pages (production-like batching). Scored with the unchanged bake/score.py against the same eye-verified GOLD (24 cipher forms) and text layers.
- Reference (API route R5, same model family): M1 24/24, M1b 0, bd word-F1 0.998, bd cipher 25/25, hw real-word share 0.98.
- CONFIRM (usable as production route): M1 ≥ 23/24 AND M1b = 0 AND bd word-F1 ≥ 0.98 AND bd cipher ≥ 24/25 AND no page with added commentary/summary AND hw outputs judged non-fabricated on visual spot check of 2 hw pages.
- FALSIFY: M1 ≤ 22/24, or any modernised archaic form (M1b > 0), or bd word-F1 < 0.97, or any page summarised/paraphrased instead of transcribed.
- In between = inconclusive at n=20; would need a larger gold set.

## 2026-12-08 07:25 UTC — RESULT: S1 Haiku subagents (subscription route) vs pre-registration
- score.py (unchanged): S1 M1 24/24, M1b 0, bd word-F1 1.000, bd cipher 25/25, typed real-word 0.99, hw real-word 0.98. Same as API route R5 (24/24, 0, 0.998, 25/25, 0.99, 0.98).
- Commentary criterion: FAILED on 1/20 pages. hw4 has two inserted editorial notes "[con annotazione: …]"; checked against the image: the interlinear additions are real ("dei carcerati per Pasqua, S. Giovanni" on 175; "Natale S." on 177) but S1 framed them editorially and put the second on 176 (one row off). No invented text found on hw4 (word-type overlap with R5 0.94; content matches image). pr1/pr5 grep hits were genuine page text.
- Verdict vs pre-reg: accuracy criteria met; strict "no commentary" condition not met → not a clean CONFIRM. A prompt change (no brackets except [?], interlinear text inline) is post-hoc and needs a fresh test on different pages.
- Cost in usage terms (from agent reports): 107,843–115,201 tokens per agent per 4 pages ≈ 27–29k tokens/page (agent overhead), vs ~1.5–2.5k tokens/page for the direct API call. Wall time 28–54 s per 4-page agent.
- P(survives 60d) that subagent Haiku matches API Haiku on cipher-form recall for this page mix = 70% (n=20, 24 gold forms).

## 2026-12-08 07:40 UTC — PRE-REGISTRATION: re-test S2 (fixed prompt, 1 page per Haiku subagent, 20 NEW pages)
- Pages (bake/retest_pages.json, seed 20261208): 6 typed pages with cipher forms (s14–s16), 4 typed pages without, 10 handwritten (n94 ×4, n199 ×4, n119 ×1, n54 ×1); none used before. JPEG 2000 px.
- Gold (bake/retest_gold.json), set by eye on the images BEFORE any S2 run: 9 cipher forms — cifre 1, decifrato 5, castelzifrè 1, cifrario 2; 0 on the 4 no-hit pages.
- Prompt v2 = bake-off prompt + "Do not use square brackets except [?]. Words written between the lines or in the margin: transcribe them inline where they appear, with no label or description."
- CONFIRM: cipher forms 9/9 (≥8/9 allowed only if the miss is an [?]) AND 0 modernised AND 0 false cipher forms on no-hit pages AND 0 pages with editorial brackets/labels (bracket content matching annot|nota|margin|illeg|timbro|firma|cancell|aggiunt|interlin|stamp|sic) AND handwritten mean word-type overlap with the API Haiku text ≥ 0.80 AND no invented text on 2 handwritten pages checked by eye.
- FALSIFY: ≤7/9, or any modernised form, or any editorial bracket/label, or handwritten overlap < 0.70.
- Also record subagent tokens per page (S1 was 27–29k/page at 4 pages per agent).

## 2026-12-08 08:05 UTC — RESULT: re-test S2 vs pre-registration (20 new pages, prompt v2, 1 page per Haiku subagent)
- Cipher forms 9/9 (eye-set gold); 0 modernised; 0 false cipher forms on the 4 no-hit pages; 0 editorial brackets/labels on any page.
- Handwritten word-type overlap with API-Haiku text: mean 0.87 (per page 0.68–1.00; hw04 0.68, hw08 0.76 lowest).
- Eye check of hw04 and hw08 against the images: no invented words in either route. BUT dates in handwritten tables are unreliable in BOTH routes: hw04 S2 shifted the year column one row for most entries (API aligned correctly); hw08 API shifted it one row (S2 aligned correctly); hw08 both misread the century (image 1728; S2 1528, API 1428).
- Verdict vs pre-reg: all CONFIRM criteria met → CONFIRM for words/cipher terms. Not validated for dates on handwritten pages (either route).
- Tokens: 91,790–101,230 per single-page subagent (vs 27–29k/page in 4-page batches) → ~90k fixed overhead per subagent. Subagents are not the efficient production path; the Claude Code CLI runner (tools off, prompt as whole system prompt) is untested for tokens (CLI not signed in here).
- P(survives 60d): subagent-Haiku matches API-Haiku on cipher-term recall for typed inventory pages = 75%; dates from handwritten tables usable without checking = 15%.

## 2026-12-08 07:20 UTC — Claude Code CLI route (ocr_claude_code.py), run by Ed's Claude Code session, commit 631cfd4
- Two runs on the 20 test pages, claude-haiku-5-5, 4 workers, 57 s for 20 pages.
- Run 1: cipher 9/9, 0 false, overlap 0.86, **6,860 tokens/page**; scorer said PASS but hw05 contained "[row 1, no number]" — a forbidden bracket the old word-list check missed → run 1 FAILS the bracket rule.
- Run 2: cipher 9/9, 0 false, no brackets except [?], overlap 0.86, 7,047 tokens/page → PASS.
- Handwritten pages unstable between runs (shared words 67–68% on hw01, hw08). Overlap measures agreement with another model run, not accuracy; no human transcription of the handwritten pages exists.
- Scorer fixed: every bracket except [?] now counts unless the same bracket appears in the source text.
- Tokens: CLI route ~7k/page vs ~92–101k/page for single-page subagents (≈14× less).
