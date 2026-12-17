"""Find Anthropic Messages API calls in JavaScript and TypeScript.

This is a tokenizer-level reader, not a parser. It blanks comments and literals so that
bracket matching is reliable, then reads the object passed to messages.create/stream.
"""

import re

from .callsite import UNKNOWN, CallSite

_CALL_RE = re.compile(r"\.messages\s*\.\s*(create|stream|parse)\s*(?:<[^()]*>)?\(")
_OPEN, _CLOSE = "([{", ")]}"
_REGEX_PREFIX = "(,=:[!&|?{};+-*%<>~^"


def mask(source: str) -> str:
    """Same length as source, with comment, string and regex contents replaced by spaces."""
    out = list(source)
    i, n, last = 0, len(source), ""

    def blank(start, end):
        for j in range(start, min(end, n)):
            if out[j] != "\n":
                out[j] = " "

    while i < n:
        c = source[i]
        if source.startswith("//", i):
            end = source.find("\n", i)
            end = n if end < 0 else end
            blank(i, end)
            i = end
        elif source.startswith("/*", i):
            end = source.find("*/", i + 2)
            end = n if end < 0 else end + 2
            blank(i, end)
            i = end
        elif c in "'\"`" or (c == "/" and (not last or last in _REGEX_PREFIX)):
            j = i + 1
            while j < n and source[j] != c:
                if source[j] == "\n" and c != "`":
                    break
                j += 2 if source[j] == "\\" else 1
            blank(i + 1, j)
            i, last = j + 1, c if c != "/" else "a"
        else:
            if not c.isspace():
                last = c
            i += 1
    return "".join(out)


def _match(masked: str, start: int) -> int:
    """Index of the bracket that closes the one at start, or -1."""
    depth = 0
    for i in range(start, len(masked)):
        if masked[i] in _OPEN:
            depth += 1
        elif masked[i] in _CLOSE:
            depth -= 1
            if depth == 0:
                return i
    return -1


def _split(masked: str, start: int, end: int):
    """Spans of the comma-separated items between two brackets."""
    depth, begin = 0, start
    for i in range(start, end):
        if masked[i] in _OPEN:
            depth += 1
        elif masked[i] in _CLOSE:
            depth -= 1
        elif masked[i] == "," and depth == 0:
            yield begin, i
            begin = i + 1
    yield begin, end


def _value(source, masked, start, end):
    while start < end and masked[start].isspace():
        start += 1
    while end > start and masked[end - 1].isspace():
        end -= 1
    text = source[start:end]
    if not text:
        return UNKNOWN
    if text[0] in "'\"`" and text[-1] == text[0] and len(text) > 1 and "${" not in text:
        return text[1:-1]
    if re.fullmatch(r"-?\d[\d_]*", text):
        return int(text.replace("_", ""))
    if re.fullmatch(r"-?\d*\.\d+", text):
        return float(text)
    if text[0] == "{" and _match(masked, start) == end - 1:
        return _object(source, masked, start, end - 1)[0]
    if text[0] == "[" and _match(masked, start) == end - 1:
        return [
            _value(source, masked, a, b)
            for a, b in _split(masked, start + 1, end - 1)
            if source[a:b].strip()
        ]
    return UNKNOWN


def _object(source, masked, start, end):
    """Keys and values of the object between braces, and whether it spreads another."""
    values, spread = {}, False
    for a, b in _split(masked, start + 1, end):
        item = masked[a:b]
        if not item.strip():
            # A quoted key or value is blank in the mask only when nothing else is there.
            continue
        if item.strip().startswith("..."):
            spread = True
            continue
        colon = item.find(":")
        if colon < 0:
            values[source[a:b].strip()] = UNKNOWN  # shorthand { model }
        else:
            key = source[a : a + colon].strip().split("\n")[-1].strip().strip("'\"")
            values[key] = _value(source, masked, a + colon + 1, b)
    return values, spread


def collect_model_names(source: str) -> dict[str, set[str]]:
    names: dict[str, set[str]] = {}
    pattern = r"\b([A-Za-z_]\w*)\s*(?:=|:)\s*(?:process\.env\.\w+\s*(?:\|\||\?\?)\s*)?"
    for found in re.finditer(pattern + r"['\"`](claude-[\w.-]+)['\"`]", source):
        names.setdefault(found.group(1), set()).add(found.group(2))
    return names


def _model_value(expression: str, names) -> tuple[str | None, str]:
    literal = re.fullmatch(r"['\"`]([^'\"`$]+)['\"`]", expression)
    if literal:
        return literal.group(1), "literal"
    fallback = re.search(r"(?:\|\||\?\?)\s*['\"`](claude-[\w.-]+)['\"`]$", expression)
    if fallback:
        return fallback.group(1), "env default"
    if re.fullmatch(r"[\w.?]+", expression):
        found = names.get(expression.split(".")[-1], set())
        if len(found) == 1:
            return next(iter(found)), "inferred" if "." in expression else "variable"
    return None, "unknown"


def _enclosing_blocks(masked: str, position: int):
    """Open-brace positions around position, innermost first."""
    stack = []
    for i in range(position):
        if masked[i] == "{":
            stack.append(i)
        elif masked[i] == "}" and stack:
            stack.pop()
    return stack[::-1]


def _swallows(source, masked, position) -> bool:
    for brace in _enclosing_blocks(masked, position):
        if not re.search(r"\btry\s*$", masked[:brace]):
            continue
        end = _match(masked, brace)
        catch = re.compile(r"\s*catch\s*(?:\([^)]*\))?\s*\{").match(masked, end + 1)
        if end < 0 or not catch:
            continue
        body_start = catch.end() - 1
        body = masked[body_start : _match(masked, body_start) + 1]
        if not re.search(r"\bthrow\b|\w\s*\(", body):
            return True
    return False


def scan(source: str, path: str, names: dict) -> list[CallSite]:
    masked = mask(source)
    mentions_claude = "anthropic" in source.lower() or "claude" in source.lower()
    sites = []
    for found in _CALL_RE.finditer(masked):
        opening = found.end() - 1
        closing = _match(masked, opening)
        if closing < 0:
            continue
        line = source.count("\n", 0, found.start()) + 1
        site = CallSite(path, line, "messages." + found.group(1))

        start, end = next(_split(masked, opening + 1, closing))
        while start < end and masked[start].isspace():
            start += 1
        if start < end and masked[start] == "{":
            obj_end = _match(masked, start)
            site.params, site.opaque_params = _object(source, masked, start, obj_end)
            for a, b in _split(masked, start + 1, obj_end):
                key, sep, _ = source[a:b].partition(":")
                if sep and key.strip().split("\n")[-1].strip() == "model":
                    expression = source[a + len(key) + 1 : b].strip()
                    site.model, site.model_origin = _model_value(expression, names)
                elif source[a:b].strip() == "model":
                    site.model, site.model_origin = _model_value("model", names)
        else:
            site.opaque_params = True

        if not mentions_claude and "max_tokens" not in site.params:
            continue
        if not (site.opaque_params or {"model", "max_tokens"} & site.params.keys()):
            continue

        blocks = _enclosing_blocks(masked, found.start())
        scope_end = _match(masked, blocks[0]) if blocks else len(masked)
        after = masked[closing : scope_end if scope_end > 0 else len(masked)]
        statement = masked[: found.start()].rsplit("\n", 1)[-1]
        assigned = re.search(r"\b(?:const|let|var)\s+(\w+)\s*=", statement)
        first = r"\s*\??\.content\s*(?:\?\.)?\[\s*0\s*\]"
        inline = re.match(r"\)\s*\)?" + first, after)
        by_name = assigned and re.search(r"\b" + assigned.group(1) + first, after)
        site.positional_read = bool(inline or by_name)
        site.swallows_errors = _swallows(source, masked, found.start())
        sites.append(site)
    return sites
