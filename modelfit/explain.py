"""Longer explanations for --detailed. Examples are generic, never taken from scanned code."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Guide:
    why: str
    fix: str
    test: str
    example: str = ""  # Python


def docs_url(model_id: str) -> str:
    """The migration guide for the model being moved to."""
    slug = model_id.removeprefix("claude-")
    return f"https://platform.claude.com/docs/en/models/{slug}/migration-guide"


GUIDES = {
    "sampling": Guide(
        "The newer models return a 400 error for these settings.",
        "Delete them. If you used a low temperature for consistency, say what you want in the "
        "prompt, or use structured outputs for a fixed shape.",
        "Run the same input several times and confirm the variation is acceptable.",
    ),
    "budget": Guide(
        "Fixed thinking budgets were replaced by adaptive thinking.",
        "Remove the budget and choose an effort level. No budget maps exactly to a level.",
        "Compare quality, cost and latency at two or three effort levels.",
        'thinking={"type": "adaptive"},\noutput_config={"effort": "medium"},',
    ),
    "disabled": Guide(
        "Sonnet 5.5 and Opus 5.5 don't accept disabled thinking.",
        'Remove the setting. On Sonnet 5.5, `{"type": "between_tools"}` turns off up-front '
        "thinking. Opus 5.5 always thinks, so lower the effort instead.",
        "Check latency and `max_tokens` with real inputs.",
    ),
    "tool_choice": Guide(
        "Sonnet 5.5 and Opus 5.5 reject forcing a tool call.",
        "Use `auto`, mark the tool `strict`, and name the tool in the prompt. The model can now "
        "answer without calling it, so handle that as a failure.",
        "Include a case where the model might answer in text, and confirm your code fails safely.",
        'tools=[{**tool, "strict": True}],  # every object needs additionalProperties: False\n'
        'tool_choice={"type": "auto"},',
    ),
    "prefill": Guide(
        "A conversation can no longer end with a partly written assistant reply.",
        "End with a user turn. Use structured outputs for format, or ask in the system prompt.",
        "Confirm the output format still parses.",
    ),
    "computer": Guide(
        "Older computer use tool versions are rejected.",
        "Declare the newer toolset and update your agent loop. Amazon Bedrock differs.",
        "Run one full agent task from start to finish.",
    ),
    "positional": Guide(
        "Thinking is on by default, so the first content block may not be text.",
        "Select blocks by `type`. This works on old and new models, so you can ship it now.",
        "Feed the parser a response that starts with a thinking block.",
        'text = "".join(b.text for b in message.content if b.type == "text")',
    ),
    "max_tokens": Guide(
        "`max_tokens` is a hard limit on thinking and reply text together. A small limit can be "
        "used up before any text appears.",
        "Raise the limit or lower the effort, then check `stop_reason`.",
        'Run your longest inputs and count how often `stop_reason` is `"max_tokens"`.',
        "max_tokens=1024,  # a starting point to measure from, not a recommendation\n"
        'output_config={"effort": "low"},',
    ),
    "output_format": Guide(
        "The parameter moved.",
        "Use `output_config.format`.",
        "Confirm structured responses still parse.",
    ),
    "tokens": Guide(
        "Newer models use a different tokenizer.",
        "Recount your prompts with the new model before estimating cost or setting limits.",
        "Compare `usage` for the same inputs on both models.",
    ),
    "hidden_error": Guide(
        "A catch-all handler turns a new failure into a silent fallback.",
        "Log the exception, and count how often the fallback runs.",
        "Force an API error and confirm you can see it.",
        'except Exception:\n    log.exception("Claude call failed; using fallback")',
    ),
}
