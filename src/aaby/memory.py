"""Bounded model context backed by the complete persisted text transcript."""
import json

from aaby.privacy import redact


def conversation_context(history: list[dict], max_chars: int = 24_000) -> dict:
    # Keep the initial user goal even when intervening dialogue no longer fits.
    entries = [{"role": m["role"], "text": redact(m["text"]),
                "run_state": m.get("run_state"), "error": m.get("error")}
               for m in history]
    first_user = next((i for i, m in enumerate(entries) if m["role"] == "user"), None)
    anchor = [entries[first_user]] if first_user is not None else []
    selected = []

    def result(messages):
        return {"messages": messages, "omitted_messages": len(entries) - len(messages)}

    for i in range(len(entries) - 1, -1, -1):
        if i == first_user:
            continue
        candidate = anchor + [entries[i]] + selected
        if len(candidate) > 40 or len(json.dumps(result(candidate), ensure_ascii=False)) > max_chars:
            break
        selected.insert(0, entries[i])
    # If no truncation, preserve legacy assistant messages that precede the first user.
    if len(anchor) + len(selected) == len(entries):
        return result(entries)
    return result(anchor + selected)
