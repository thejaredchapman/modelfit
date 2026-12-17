"""Snapshot of model status and list prices. Update from the sources when models change."""

import re
from dataclasses import dataclass
from datetime import date

AS_OF = date(2026, 12, 17)
SOURCES = (
    "https://platform.claude.com/docs/en/about-claude/model-deprecations",
    "https://platform.claude.com/docs/en/about-claude/pricing",
)


@dataclass(frozen=True)
class Model:
    id: str
    family: str
    price: tuple[float, float] | None  # USD per million input, output tokens
    thinks_by_default: bool = False
    new_tokenizer: bool = False
    deprecated: bool = False
    retires: date | None = None
    replacement: str | None = None

    def status(self, today: date) -> str:
        if self.retires and today >= self.retires:
            return "retired"
        return "deprecated" if self.deprecated else "active"


def _old(id, family, price, retires, replacement):
    return Model(id, family, price, deprecated=True, retires=retires, replacement=replacement)


def _new(id, family, price):
    return Model(id, family, price, thinks_by_default=True, new_tokenizer=True)


_MODELS = [
    _new("claude-fable-5-2", "fable", (8, 40)),
    _new("claude-fable-5-1", "fable", (10, 50)),
    _new("claude-fable-5", "fable", (10, 50)),
    _new("claude-mythos-5-2", "mythos", (8, 40)),
    _new("claude-mythos-5-1", "mythos", (10, 50)),
    _new("claude-mythos-5", "mythos", (10, 50)),
    _new("claude-opus-5-5", "opus", (4, 20)),
    _new("claude-opus-5", "opus", (5, 25)),
    Model("claude-opus-4-8", "opus", (5, 25), new_tokenizer=True),
    Model("claude-opus-4-7", "opus", (5, 25), new_tokenizer=True),
    Model("claude-opus-4-6", "opus", (5, 25)),
    _old("claude-opus-4-5", "opus", (5, 25), date(2027, 1, 22), "claude-opus-5-5"),
    _old("claude-opus-4-1", "opus", (15, 75), date(2026, 8, 5), "claude-opus-4-8"),
    _old("claude-opus-4", "opus", (15, 75), date(2026, 6, 15), "claude-opus-4-8"),
    _old("claude-3-opus", "opus", None, date(2026, 1, 5), "claude-opus-4-8"),
    _new("claude-sonnet-5-5", "sonnet", (2, 10)),
    _new("claude-sonnet-5", "sonnet", (2, 10)),
    Model("claude-sonnet-4-6", "sonnet", (3, 15)),
    _old("claude-sonnet-4-5", "sonnet", (3, 15), date(2026, 11, 30), "claude-sonnet-5-5"),
    _old("claude-sonnet-4", "sonnet", (3, 15), date(2026, 6, 15), "claude-sonnet-5-5"),
    _old("claude-3-7-sonnet", "sonnet", None, date(2026, 2, 19), "claude-sonnet-5-5"),
    _old("claude-3-5-sonnet", "sonnet", None, date(2025, 10, 28), "claude-sonnet-5-5"),
    _old("claude-3-sonnet", "sonnet", None, date(2025, 7, 21), "claude-sonnet-5-5"),
    _new("claude-haiku-5-5", "haiku", (0.10, 0.50)),
    Model("claude-haiku-4-5", "haiku", (1, 5)),
    _old("claude-3-5-haiku", "haiku", None, date(2026, 2, 19), "claude-haiku-4-5"),
    _old("claude-3-haiku", "haiku", None, date(2026, 4, 20), "claude-haiku-4-5"),
]

MODELS = {m.id: m for m in _MODELS}
LATEST = {
    "fable": "claude-fable-5-2",
    "mythos": "claude-mythos-5-2",
    "opus": "claude-opus-5-5",
    "sonnet": "claude-sonnet-5-5",
    "haiku": "claude-haiku-5-5",
}

MODEL_ID_RE = re.compile(
    r"claude-(?:(?:opus|sonnet|haiku|fable|mythos)-\d+(?:-\d+)*|3(?:-\d)?-(?:opus|sonnet|haiku)"
    r"(?:-\d{8}|-latest)?)"
)


def lookup(model_id: str) -> Model | None:
    """Find a model from any spelling: dated, -latest, -4-0 or platform-prefixed."""
    found = MODEL_ID_RE.search(model_id or "")
    if not found:
        return None
    name = re.sub(r"(-\d{8}|-latest)$", "", found.group(0))
    name = re.sub(r"^(claude-(?:opus|sonnet)-4)-0$", r"\1", name)
    return MODELS.get(name)
