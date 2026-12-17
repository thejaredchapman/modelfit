"""Made-up support-ticket router, used to demonstrate modelfit."""

import anthropic

client = anthropic.Anthropic()


def route(ticket: str) -> str:
    try:
        message = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=16,
            messages=[{"role": "user", "content": f"Label as billing or bug: {ticket}"}],
        )
        return message.content[0].text.strip()
    except Exception:
        pass
    return "bug"
