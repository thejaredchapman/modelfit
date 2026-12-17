# A walkthrough of `modelfit`

## The problem

A new model is released, often with a lower price or better results. In code, switching looks like a one-line change. But a model change can also change which settings the API accepts and what a response looks like.

The sample router shows this. It sorts a support ticket into "billing" or "bug", using `max_tokens=16`, and reads the reply from `content[0]`. On Haiku 4.5 that's reasonable. Haiku 5.5 thinks by default, so thinking can use up those 16 tokens, and the first block may not be text. The router also has `except Exception: pass`, so it would likely return `"bug"` for every ticket and report nothing.

`modelfit` looks for this kind of problem before you switch.

## Step 1: Run it

You need Python 3.10 or later. There are no dependencies and no API key.

```bash
cd modelfit
python3 -m modelfit examples/sample_repo
python3 -m modelfit /path/to/project --detailed -o modelfit-report.md
```

The first command prints a short report. The second writes a detailed one to a file.

## Step 2: What it reads

It walks the folder and reads source and config files. It skips `.env` files, dependency folders such as `node_modules`, build output, hidden folders, links and files over 1 MB. It makes no network calls.

In Python and JavaScript/TypeScript it looks for `messages.create`, `messages.stream` and `messages.parse`. For each call it records:

- **The model**, whether written directly, held in a variable or set as an environment default
- **The settings**, such as `max_tokens`, `temperature` and `tool_choice`
- **How the reply is read**, especially `content[0]`
- **Whether errors are hidden** by a catch-all handler

If two definitions conflict, it doesn't guess. It says it can't tell.

## Step 3: Read the verdicts

| Verdict | What to do |
|---|---|
| **Must migrate** | Plan this first, because the model is deprecated or retired |
| **Fix now** | You're on the latest model and the code has a problem with it |
| **Fix before switching** | Change the code, then test the newer model |
| **Worth benchmarking** | Nothing checked blocks it, so test it on your own inputs |
| **Can't tell** | Find where the model is set and check by hand |
| **No action** | Nothing to change |

Each finding also has a severity:

- **breaks:** the API would reject the request.
- **likely wrong:** the request succeeds, but your code will probably misbehave.
- **check:** worth a look, but not evidence of a problem.

There is deliberately no "Switch" verdict. Reading code can't show that another model does your task better.

## Step 4: Fix the findings

For the sample router, these changes address the problems:

```python
message = client.messages.create(
    model="claude-haiku-5-5",
    max_tokens=1024,  # room for thinking and the answer
    output_config={"effort": "low"},  # keep a simple task quick
    messages=[...],
)
return "".join(b.text for b in message.content if b.type == "text").strip()
```

```python
except Exception:
    log.exception("Routing failed; using fallback")
```

Treat 1024 as a starting point. Run real tickets and check `stop_reason` to see whether replies are being cut off.

## Step 5: Test before switching

1. Collect 20 to 50 real inputs, including the awkward ones.
2. Write down the answer you expect for each.
3. Run both models on all of them, more than once.
4. Compare correct answers, cost per correct answer and the slowest response times.
5. Roll out to a little traffic first, and keep a way back.

`modelfit` doesn't run this for you yet. It's the planned second release.

## What it can miss

- Settings built at runtime or passed through helpers
- Raw HTTP calls, batch requests and other languages
- A reply parsed in a different function from the one that made the call
- Differences on Amazon Bedrock or Google Cloud
- Models or retirement dates announced after December 17, 2026

A clean report means no rule matched. It doesn't mean the switch is safe.

## What I learned on real code

On my own projects it flagged likely breakage in two of them before any model change. It also found a forced `tool_choice` in a demo that already defaulted to Sonnet 5.5 and Opus 5.5, which the migration guides say those models reject. I've changed that code and tested the fix.
