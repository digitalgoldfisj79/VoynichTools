# Contributing to VoynichTools

Thanks for offering a tool. This repository uses a fork-and-pull-request workflow, so you don't need to be added as a collaborator.

## Steps

1. Fork this repository to your own GitHub account.
2. Create a branch in your fork, e.g. `add-my-tool`.
3. Put your tool in its own folder: `tools/<tool-name>/`.
4. Add a `README.md` in that folder (see below).
5. Open a pull request against `main` in this repository and fill in the template.

The maintainer reviews every pull request. Changes may be requested before merging.

## What each tool's README should cover

- **Purpose:** what the tool does, in a sentence or two.
- **Inputs:** which transliteration(s) or images it expects (e.g. ZL, IVTFF version, Beinecke IIIF).
- **Outputs:** what it produces.
- **How to run:** dependencies and a command or two.
- **Known-answer check:** if the tool computes anything, show it working on data where the right answer is known.
- **Limitations:** what it does not do, or where it may give misleading results.

## Ground rules

- One tool per pull request where possible.
- Keep changes inside your own `tools/<tool-name>/` folder. Changes to shared files (README, CONTRIBUTING, `.github/`) should be a separate pull request.
- Don't commit large data files, API keys, passwords or other secrets.
- Only submit code you have the right to share, and state its licence in your tool's README.
