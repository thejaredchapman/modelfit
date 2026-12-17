"""Find Anthropic Messages API calls in Python source with the ast module."""

import ast

from .callsite import UNKNOWN, CallSite

_BROAD = {"Exception", "BaseException"}


def parse(source: str) -> ast.Module | None:
    try:
        return ast.parse(source)
    except (SyntaxError, ValueError):
        return None


def _value(node):
    """Literal value of a node. Containers keep their readable parts."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Dict):
        return {
            k.value: _value(v)
            for k, v in zip(node.keys, node.values, strict=True)
            if isinstance(k, ast.Constant)
        }
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_value(e) for e in node.elts]
    return UNKNOWN


def _model_value(node, names) -> tuple[str | None, str]:
    """Resolve an expression to a model string, following names and env defaults."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value, "literal"
    if isinstance(node, ast.Call):
        func = ast.unparse(node.func)
        if func in ("os.getenv", "os.environ.get", "getenv") and len(node.args) == 2:
            value, _ = _model_value(node.args[1], names)
            return value, "env default" if value else "unknown"
    if isinstance(node, ast.BoolOp):
        for part in reversed(node.values):
            value, _ = _model_value(part, names)
            if value:
                return value, "env default"
    if isinstance(node, (ast.Name, ast.Attribute)):
        key = node.id if isinstance(node, ast.Name) else node.attr
        found = names.get(key, set())
        if len(found) == 1:
            origin = "variable" if isinstance(node, ast.Name) else "inferred"
            return next(iter(found)), origin
    return None, "unknown"


def collect_model_names(tree: ast.Module) -> dict[str, set[str]]:
    """Names assigned a Claude model string anywhere in one module, including defaults."""
    names: dict[str, set[str]] = {}

    def add(key, node):
        value, _ = _model_value(node, names)
        if value and "claude" in value:
            names.setdefault(key, set()).add(value)

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, (ast.Name, ast.Attribute)):
                    add(target.id if isinstance(target, ast.Name) else target.attr, node.value)
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            if isinstance(node.target, ast.Name):
                add(node.target.id, node.value)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = node.args.posonlyargs + node.args.args
            pairs = list(zip(args[::-1], node.args.defaults[::-1], strict=False))
            pairs += zip(node.args.kwonlyargs, node.args.kw_defaults, strict=True)
            for arg, default in pairs:
                if default is not None:
                    add(arg.arg, default)
    return names


def _method(func) -> str | None:
    parts = []
    while isinstance(func, ast.Attribute):
        parts.append(func.attr)
        func = func.value
    parts.reverse()
    if len(parts) >= 2 and parts[-2] == "messages" and parts[-1] in ("create", "stream", "parse"):
        return "messages." + parts[-1]
    return None


def _is_first_block(node) -> bool:
    """True for <something>.content[0]."""
    return (
        isinstance(node, ast.Subscript)
        and isinstance(node.value, ast.Attribute)
        and node.value.attr == "content"
        and isinstance(node.slice, ast.Constant)
        and node.slice.value == 0
    )


def _swallows(try_node: ast.Try) -> bool:
    for handler in try_node.handlers:
        kind = handler.type
        if kind is not None and not (isinstance(kind, ast.Name) and kind.id in _BROAD):
            continue
        body = ast.Module(body=handler.body, type_ignores=[])
        if not any(isinstance(n, (ast.Raise, ast.Call)) for n in ast.walk(body)):
            return True
    return False


def scan(tree: ast.Module, source: str, path: str, names: dict) -> list[CallSite]:
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    mentions_claude = "anthropic" in source.lower() or "claude" in source.lower()
    sites = []

    def ancestors(node):
        while node in parents:
            node = parents[node]
            yield node

    for call in ast.walk(tree):
        if not isinstance(call, ast.Call):
            continue
        method = _method(call.func)
        if not method:
            continue
        kwargs = {k.arg: k.value for k in call.keywords if k.arg}
        # Other SDKs also have messages.create, so require a sign that this is Claude.
        if not mentions_claude and "max_tokens" not in kwargs:
            continue
        if "model" not in kwargs and "max_tokens" not in kwargs:
            if not any(k.arg is None for k in call.keywords):
                continue

        site = CallSite(path, call.lineno, method)
        site.opaque_params = any(k.arg is None for k in call.keywords)
        site.params = {name: _value(node) for name, node in kwargs.items()}
        if "model" in kwargs:
            site.model, site.model_origin = _model_value(kwargs["model"], names)

        chain = [call, *ancestors(call)]
        scope = next(
            (n for n in chain if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))), tree
        )
        targets = set()
        for node in chain:
            if isinstance(node, ast.Assign):
                targets |= {t.id for t in node.targets if isinstance(t, ast.Name)}
        for node in ast.walk(scope):
            if not _is_first_block(node):
                continue
            base = node.value.value
            base = base.value if isinstance(base, ast.Await) else base
            if base is call or (isinstance(base, ast.Name) and base.id in targets):
                site.positional_read = True
        for child, parent in zip(chain, chain[1:], strict=False):
            if isinstance(parent, ast.Try) and child in parent.body and _swallows(parent):
                site.swallows_errors = True
        sites.append(site)
    return sorted(sites, key=lambda s: s.line)
