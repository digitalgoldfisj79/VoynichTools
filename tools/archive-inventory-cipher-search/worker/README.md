# Worker for Inventory Cipher Finder

The app (built in Lovable) discovers inventories and stores pages. Its server cannot download or split
large PDFs, so this worker does that and OCRs scanned pages. It runs as a GitHub Action
(`.github/workflows/inventory-worker.yml`): every 6 hours, or on demand from the Actions tab.

For each `process_inventory` job it:

1. downloads the inventory PDF;
2. stores pages that have a text layer as they are;
3. cuts each scanned page into a single-page PDF and has `anthropic/claude-haiku-5.5` (via OpenRouter)
   transcribe it with an exact-transcription prompt;
4. writes every page back through `POST <app>/api/public/worker/<action>`.

It checks the app's daily OCR budget before each page. When the budget or the time limit is reached,
it puts the rest of the inventory back in the queue with the finished pages listed, so nothing is
OCR'd twice. A spent budget stops the whole run.

## Repository secrets

| Secret | Value |
|---|---|
| `WORKER_API_URL` | `https://<published app address>/api/public/worker` |
| `WORKER_TOKEN` | the same long random string as the app's `WORKER_TOKEN` secret |
| `OPENROUTER_API_KEY` | an OpenRouter key with a spending limit |

## Why Haiku

In a pre-registered comparison of 5 OCR routes and Tesseract on 20 Florence pages, Haiku was the
cheapest route to keep all 24 checked cipher spellings exact (e.g. Cyfra, Cifera, ciffere) on both
image and PDF input. It also transcribed a calligraphic register page correctly row by row.
Gemini 3.1 Flash-Lite matched it on images but modernised Cyfra to Cifra when given PDFs.
DeepSeek and Ling each modernised one spelling, and DeepSeek invented text on handwriting.

## Tested

The worker was run against `mock_api_for_tests.py` (a local stand-in for the app's API) on two real
Florence inventories:

- 25 text-layer pages were stored.
- 2 scanned pages were OCR'd for $0.002.
- A budget stop re-queued the remainder.
- The next run OCR'd only the missing page.

It has not yet been run against the deployed app.
