
"""Shared compatibility helpers for tests against supported AstrBot SDKs."""

def dump_history(messages: list) -> list[dict]:
    from astrbot.core.agent import message

    dump = getattr(message, "dump_messages", None) or message.dump_messages_with_checkpoints
    return dump(messages)
