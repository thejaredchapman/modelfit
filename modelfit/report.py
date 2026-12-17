"""Render a scan as Markdown. The report holds paths and settings, never source code."""

from datetime import date

from . import rules
from .catalog import AS_OF, SOURCES, Model, lookup
from .discover import Scan
from .explain import GUIDES, docs_url

_MEANING = {
    rules.MUST_MIGRATE: "The current model is deprecated or retired.",
    rules.FIX_NOW: "Already on the latest model, but the code has a problem with it.",
    rules.FIX_FIRST: "A newer model exists and the code needs changes first.",
    rules.BENCHMARK: "A newer model exists and nothing checked here blocks it.",
    rules.CANT_TELL: "The model is set somewhere this scan can't read.",
    rules.NO_ACTION: "Already on the latest model in its family.",
}


def _price(model: Model) -> str:
    if not model.price:
        return "price not listed"
    text = " / ".join(f"${p:.2f}" if p < 1 else f"${p:g}" for p in model.price)
    return text + " (higher over 100k prompt tokens)" if model.id == "claude-haiku-5-5" else text


def _site(a: rules.Assessment, today: date) -> list[str]:
    site = a.site
    lines = [f"### `{site.path}:{site.line}` — {a.verdict}", ""]
    if a.current is None:
        shown = f"`{site.model}` is not in the catalog" if site.model else "not readable"
        lines.append(f"- Model: {shown}")
        if a.findings:
            lines.append("- If this runs on, or moves to, Sonnet or Opus 5.5:")
            lines += [f"  - **{f.severity}:** {f.message}" for f in a.findings]
        return lines + [""]
    status = a.current.status(today)
    note = f", {status}" if status != "active" else ""
    if a.current.retires:
        note += f" (retirement date {a.current.retires})"
    lines.append(f"- Model: `{a.current.id}`{note}, from {site.model_origin}")
    if a.target.id != a.current.id:
        lines.append(
            f"- Candidate: `{a.target.id}`. List price per million input/output tokens: "
            f"{_price(a.current)} → {_price(a.target)}"
        )
    for name in a.also_try:
        lines.append(f"- Cheaper tier to test as well: `{name}` (compatibility not checked)")
    lines += [f"- **{f.severity}:** {f.message}" for f in a.findings]
    return lines + [""]


def _details(a: rules.Assessment) -> list[str]:
    site = a.site
    # Names only: values such as prompts stay out of the report.
    names = ", ".join(f"`{name}`" for name in site.params) or "none readable"
    lines = [f"**Call:** `{site.method}`. **Parameters read:** {names}.", ""]
    if site.opaque_params:
        lines += ["Some parameters are passed indirectly, so this list is incomplete.", ""]
    seen = set()
    # Unknown models are checked against Sonnet's rules, so link that guide.
    target = a.target.id if a.target else "claude-sonnet-5-5"
    for finding in a.findings:
        guide = GUIDES.get(finding.topic)
        if not guide or finding.topic in seen:
            continue
        seen.add(finding.topic)
        lines += [
            f"#### {finding.message}",
            "",
            f"- **Why:** {guide.why}",
            f"- **Fix:** {guide.fix}",
            f"- **Test:** {guide.test}",
            f"- **Docs:** {docs_url(target)}",
            "",
        ]
        if guide.example and site.path.endswith(".py"):
            lines += ["```python", guide.example, "```", ""]
    if not a.findings:
        lines += ["No rule matched. That is not proof the call is safe on another model.", ""]
    return lines


_NEXT_STEPS = [
    "## Before you switch",
    "",
    "1. Fix **breaks** and **likely wrong** findings. Many fixes also work on your current model.",
    "2. Collect 20 to 50 real inputs, including the awkward ones, with the output you expect.",
    "3. Run your current model and the candidate on the same inputs, more than once.",
    "4. Compare correct results, cost per correct result, and slowest response times.",
    "5. Roll out to a small share of traffic first, and keep a way back.",
    "",
]


def render(scan: Scan, root_name: str, today: date, detailed: bool = False) -> str:
    assessed = [rules.assess(site, today) for site in scan.sites]
    assessed.sort(key=lambda a: rules.VERDICTS.index(a.verdict))
    lines = [
        f"# modelfit report: {root_name}",
        "",
        f"Scanned {scan.files_read} files on {today}. Model data as of {AS_OF}.",
        "",
    ]
    if (today - AS_OF).days > 60:
        lines += [
            "> **The model data is more than 60 days old.** Newer models and retirement "
            "dates may be missing.",
            "",
        ]
    lines += [
        "This is a static scan. It can show that something will break, "
        "not that another model is better.",
        "",
        "## Summary",
        "",
    ]
    if not assessed:
        lines += ["No Claude SDK calls were recognized. See the model IDs below.", ""]
    else:
        lines += ["| Verdict | Call sites | Meaning |", "|---|---|---|"]
        for verdict in rules.VERDICTS:
            count = sum(a.verdict == verdict for a in assessed)
            if count:
                lines.append(f"| {verdict} | {count} | {_MEANING[verdict]} |")
        lines += ["", "## Call sites", ""]
        for a in assessed:
            lines += _site(a, today)
            if detailed:
                lines += _details(a)

    if detailed and assessed:
        lines += _NEXT_STEPS
    lines += ["## Model IDs mentioned", ""]
    if not scan.references:
        lines += ["None found.", ""]
    else:
        lines += [
            "Includes config, defaults, tests and raw HTTP calls, "
            "which are not analyzed as call sites.",
            "",
            "| Model ID | Status | Places | First seen |",
            "|---|---|---|---|",
        ]
        for name, places in sorted(scan.references.items()):
            model = lookup(name)
            status = model.status(today) if model else "not in catalog"
            path, line = places[0]
            lines.append(f"| `{name}` | {status} | {len(places)} | `{path}:{line}` |")
        lines.append("")

    if scan.skipped:
        lines += ["## Not scanned", ""] + [f"- {item}" for item in scan.skipped] + [""]
    lines += ["## Sources", ""] + [f"- {url}" for url in SOURCES]
    return "\n".join(lines) + "\n"
