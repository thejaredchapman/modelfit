"""Compatibility rules and the verdict for each call site.

Every rule comes from the Claude migration guides for Haiku, Sonnet and Opus 5.5.
"""

from dataclasses import dataclass, field
from datetime import date

from .callsite import UNKNOWN, CallSite
from .catalog import LATEST, MODELS, Model, lookup

ERROR = "breaks"  # the API rejects the request
RISK = "likely wrong"  # the request succeeds but the code probably misbehaves
CHECK = "check"  # worth a look; not evidence of a problem

MUST_MIGRATE = "Must migrate"
FIX_NOW = "Fix now"
FIX_FIRST = "Fix before switching"
BENCHMARK = "Worth benchmarking"
NO_ACTION = "No action"
CANT_TELL = "Can't tell"
VERDICTS = [MUST_MIGRATE, FIX_NOW, FIX_FIRST, BENCHMARK, CANT_TELL, NO_ACTION]

GUIDED = {"claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"}


@dataclass
class Finding:
    severity: str
    message: str
    topic: str = ""  # key into explain.GUIDES


@dataclass
class Assessment:
    site: CallSite
    verdict: str
    current: Model | None = None
    target: Model | None = None
    findings: list[Finding] = field(default_factory=list)
    also_try: list[str] = field(default_factory=list)


def _thinking_type(site):
    thinking = site.params.get("thinking")
    return thinking.get("type") if isinstance(thinking, dict) else None


def check(site: CallSite, current: Model, target: Model) -> list[Finding]:
    """Problems with sending this call to target instead of current."""
    out: list[Finding] = []
    add = lambda severity, message, topic="": out.append(Finding(severity, message, topic))  # noqa: E731
    params, to = site.params, target.id
    switching = current.id != to

    if to not in GUIDED:
        add(CHECK, f"Compatibility rules for {to} are not covered by this version.")
        return out

    sampling = [p for p in ("temperature", "top_p", "top_k") if p in params]
    if sampling:
        add(
            ERROR,
            f"`{'`, `'.join(sampling)}` is rejected. Remove it and steer with the prompt.",
            "sampling",
        )

    kind = _thinking_type(site)
    if kind == "enabled":
        add(
            ERROR,
            'Thinking budgets are rejected. Use `{"type": "adaptive"}` and set effort.',
            "budget",
        )
    if kind == "disabled" and to != "claude-haiku-5-5":
        add(ERROR, '`thinking: {"type": "disabled"}` is rejected.', "disabled")

    choice = params.get("tool_choice")
    if (
        to != "claude-haiku-5-5"
        and isinstance(choice, dict)
        and choice.get("type")
        in (
            "any",
            "tool",
        )
    ):
        add(ERROR, "Forced `tool_choice` is rejected. Use `auto` with strict tools.", "tool_choice")

    messages = params.get("messages")
    if isinstance(messages, list) and messages:
        if isinstance(messages[-1], dict) and messages[-1].get("role") == "assistant":
            add(ERROR, "Assistant prefill is rejected. End `messages` with a user turn.", "prefill")

    tools = params.get("tools")
    for tool in tools if isinstance(tools, list) else []:
        if isinstance(tool, dict) and str(tool.get("type", "")).startswith("computer_2"):
            add(
                ERROR,
                "Old computer use tool. Use `computer_toolset_20260801` (Bedrock differs).",
                "computer",
            )

    thinks = not (to == "claude-sonnet-5-5" and kind == "between_tools")
    ran_without = kind == "disabled" or (kind is None and not current.thinks_by_default)
    if thinks and site.positional_read:
        add(
            RISK, "Reads `content[0]`, which can be a thinking block. Select by type.", "positional"
        )

    limit = params.get("max_tokens")
    if thinks and switching and ran_without:
        if isinstance(limit, int) and limit <= 256:
            add(
                RISK,
                f"`max_tokens={limit}` also has to cover thinking. It can stop before text.",
                "max_tokens",
            )
        elif isinstance(limit, int) and limit <= 1024:
            add(
                CHECK,
                f"`max_tokens={limit}` now covers thinking plus text. Confirm it is enough.",
                "max_tokens",
            )
        elif limit is None or limit is UNKNOWN:
            add(
                CHECK,
                "`max_tokens` isn't readable here. It now covers thinking plus text.",
                "max_tokens",
            )

    if "output_format" in params:
        add(CHECK, "`output_format` is deprecated. Use `output_config.format`.", "output_format")
    if switching and target.new_tokenizer and not current.new_tokenizer:
        add(CHECK, "The same text is about 30% more tokens. Recount limits and cost.", "tokens")
    if site.swallows_errors and any(f.severity != CHECK for f in out):
        add(CHECK, "A broad error handler around this call would hide the failure.", "hidden_error")
    if site.opaque_params:
        add(CHECK, "Some parameters are passed indirectly and were not checked.")
    return out


def _cheaper_candidates(site: CallSite, current: Model) -> list[str]:
    if current.family in ("fable", "opus"):
        return [LATEST["sonnet"]]
    limit = site.params.get("max_tokens")
    if current.family == "sonnet" and isinstance(limit, int) and limit <= 256:
        return [LATEST["haiku"]]
    return []


def assess(site: CallSite, today: date) -> Assessment:
    current = lookup(site.model) if site.model else None
    if current is None:
        # The model is unknown, but most breaking settings don't depend on it.
        assumed, strictest = MODELS["claude-haiku-4-5"], MODELS[LATEST["sonnet"]]
        found = [
            f
            for f in check(site, assumed, strictest)
            if f.severity != CHECK or (site.opaque_params and "indirectly" in f.message)
        ]
        return Assessment(site, CANT_TELL, findings=found)
    target = MODELS[LATEST[current.family]]
    findings = check(site, current, target)
    blocking = any(f.severity in (ERROR, RISK) for f in findings)

    if current.status(today) != "active":
        verdict = MUST_MIGRATE
    elif current.id == target.id:
        verdict = FIX_NOW if blocking else NO_ACTION
    else:
        verdict = FIX_FIRST if blocking else BENCHMARK
    also = _cheaper_candidates(site, current)
    return Assessment(site, verdict, current, target, findings, also)
