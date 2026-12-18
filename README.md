# modelfit

A new Claude model ships. Changing one string is tempting. `modelfit` tells you what else
that change involves.

It scans a repository for Claude API calls and reports, for each one:

- whether its model is deprecated or retired
- what would break, or quietly misbehave, on the newer model
- which models are worth benchmarking, with list prices

It runs offline. No API key, no network calls, no telemetry, and it never opens `.env` files.

## Run it

Needs Python 3.10 or later. No dependencies.

```bash
git clone https://github.com/thejaredchapman/modelfit.git && cd modelfit
python3 -m modelfit /path/to/your/project -o modelfit-report.md
```

Add `--detailed` to get the reason, fix, test and documentation link for each finding.

Try it on the made-up sample first: `python3 -m modelfit examples/sample_repo`.

## Verdicts

| Verdict | Meaning |
|---|---|
| Must migrate | The current model is deprecated or retired |
| Fix now | Already on the latest model, and the code has a problem with it |
| Fix before switching | A newer model exists and the code needs changes first |
| Worth benchmarking | A newer model exists and nothing checked here blocks it |
| Can't tell | The model is set somewhere a static scan can't read |
| No action | Already on the latest model in its family |

There is no "Switch" verdict. A scan can show that something breaks, not that a model is better
for your task. Benchmarking on your own cases is planned for the next release.

## Limits

- Reads Python and JavaScript/TypeScript calls to `messages.create`, `stream` and `parse`.
  Raw HTTP, batches, other SDK wrappers and other languages only show up in the model ID list.
- Parameters built at runtime are not checked. A clean result is not proof a call is safe.
- JavaScript is read with a lightweight tokenizer, not a full parser.
- Compatibility rules cover moves to Haiku, Sonnet and Opus 5.5.
- Rules assume the first-party Claude API. Bedrock and Google Cloud differ in places.
- Model status and prices are a snapshot (see `AS_OF` in `modelfit/catalog.py`).

For making the code changes themselves, Claude Code has `/claude-api migrate`.

## Tell me what it got wrong

Open an issue with the verdict you expected and a minimal snippet that reproduces it.
Please don't paste private code.

## Develop

```bash
python3 -m unittest discover -s tests -t .
uvx ruff check . && uvx ruff format --check .
```

CI runs the tests on Python 3.10, 3.12 and 3.14, then lint and a smoke run on the sample repo
(`.github/workflows/ci.yml`).
