"""Pure OneBot payload and message-chain helpers for anti-recall capture.

Network access, cache persistence and event orchestration belong to the service.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

from .helper_utils import clean_text

_IMAGE_SEGMENT_TYPES = {"image", "flash", "mface"}
_STATIC_REPLY_LABEL = "\u3010\u5f15\u7528\u6d88\u606f\u3011"
_CQ_SEGMENT = re.compile(r"\[CQ:([A-Za-z_]+)((?:,[^\]]*)?)\]")
_CQ_ENTITY_REPLACEMENTS = {
    "&#91;": "[",
    "&#93;": "]",
    "&#44;": ",",
    "&amp;": "&",
}


def _decode_cq_entities_once(value: str, *, parameter: bool = False) -> str:
    """Decode OneBot CQ entities once, without decoding newly exposed entities."""

    return re.sub(
        r"&#91;|&#93;|&#44;|&amp;" if parameter else r"&#91;|&#93;|&amp;",
        lambda match: _CQ_ENTITY_REPLACEMENTS[match.group(0)],
        value,
    )


def _parse_cq_string(value: str) -> Any:
    """Convert CQ codes to OneBot segments while preserving surrounding text."""

    matches = list(_CQ_SEGMENT.finditer(value))
    segments: list[dict[str, Any]] = []
    cursor = 0
    for match in matches:
        if match.start() > cursor:
            segments.append(
                _text_segment(_decode_cq_entities_once(value[cursor : match.start()]))
            )

        data: dict[str, str] = {}
        for item in match.group(2).lstrip(",").split(","):
            key, separator, raw_value = item.partition("=")
            if separator:
                data[key] = _decode_cq_entities_once(raw_value, parameter=True)
        segment_type = match.group(1).casefold()
        if segment_type == "text" and "text" in data:
            segments.append(_text_segment(data["text"]))
        else:
            segments.append({"type": segment_type, "data": data})
        cursor = match.end()

    if cursor < len(value):
        segments.append(_text_segment(_decode_cq_entities_once(value[cursor:])))
    return segments


def normalize_message(value: Any) -> Any:
    """Normalize CQ strings once; structured segments already contain raw values."""

    if isinstance(value, str):
        return _parse_cq_string(value)
    return _json_safe(value)


def unwrap_onebot_payload(value: Any) -> dict[str, Any]:
    """Read direct OneBot payloads and common API response wrappers."""

    if isinstance(value, Mapping):
        payload = dict(value)
    elif isinstance(value, str):
        try:
            parsed = json.loads(value)
        except (TypeError, ValueError):
            return {}
        return unwrap_onebot_payload(parsed)
    else:
        return {}

    for _ in range(3):
        nested = payload.get("data")
        if not isinstance(nested, Mapping):
            nested = payload.get("result")
        if not isinstance(nested, Mapping):
            break
        if any(
            key in payload
            for key in (
                "post_type",
                "message_type",
                "notice_type",
                "message_id",
                "group_id",
            )
        ):
            break
        payload = dict(nested)
    return payload


def extract_event_payload(event: Any) -> dict[str, Any]:
    """Merge raw event variants, preferring the most complete OneBot payload."""

    message_obj = getattr(event, "message_obj", None)
    candidates = (
        getattr(message_obj, "raw_message", None),
        getattr(event, "raw_message", None),
        getattr(event, "raw_event", None),
    )
    payloads = [
        payload
        for candidate in candidates
        if (payload := unwrap_onebot_payload(candidate))
    ]
    if not payloads:
        return {}

    identifying_fields = (
        "post_type",
        "message_type",
        "notice_type",
        "group_id",
        "message_id",
        "message",
        "user_id",
        "sender",
        "operator_id",
    )

    def completeness(payload: Mapping[str, Any]) -> tuple[int, int]:
        present = sum(
            key in payload and payload[key] not in (None, "", [], {})
            for key in identifying_fields
        )
        return present, len(payload)

    # Fill missing fields from poorer adapter views, then let the richest view
    # decide conflicting values. This keeps segments present in one view while
    # recovering IDs and event types exposed only by raw_event.
    richest = max(payloads, key=completeness)
    merged: dict[str, Any] = {}
    for payload in payloads:
        for key, value in payload.items():
            if value not in (None, "", [], {}) and key not in merged:
                merged[key] = value
    merged.update(
        (key, value)
        for key, value in richest.items()
        if value not in (None, "", [], {})
    )
    return merged


def is_group_recall(payload: Mapping[str, Any]) -> bool:
    return (
        clean_text(payload.get("post_type")).casefold() == "notice"
        and clean_text(payload.get("notice_type")).casefold() == "group_recall"
    )


def is_group_message(payload: Mapping[str, Any], event: Any) -> bool:
    if clean_text(payload.get("post_type")).casefold() in {
        "notice",
        "request",
        "meta_event",
    }:
        return False
    message_type = clean_text(payload.get("message_type")).casefold()
    if message_type in {"group", "group_message"}:
        return True
    if payload.get("group_id") is None:
        return False
    getter = getattr(event, "get_message_type", None)
    event_type = clean_text(getter() if callable(getter) else "").casefold()
    return not event_type or "group" in event_type


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return clean_text(value)


def _event_id(payload: Mapping[str, Any], event: Any, key: str) -> str:
    value = clean_text(payload.get(key))
    if value:
        return value
    message_obj = getattr(event, "message_obj", None)
    return clean_text(getattr(message_obj, key, ""))


def _component_type_name(component: Any) -> str:
    component_type = getattr(component, "type", None)
    name = clean_text(getattr(component_type, "name", "")) or clean_text(component_type)
    if not name:
        name = component.__class__.__name__
    return name.casefold()


def _component_to_segment(component: Any) -> dict[str, Any] | None:
    type_name = _component_type_name(component)
    if type_name in {"plain", "text"}:
        return {
            "type": "text",
            "data": {"text": clean_text(getattr(component, "text", ""))},
        }
    if type_name == "at":
        return {"type": "at", "data": {"qq": clean_text(getattr(component, "qq", ""))}}
    if type_name == "face":
        return {
            "type": "face",
            "data": {"id": clean_text(getattr(component, "id", ""))},
        }
    if type_name in {"image", "flash"}:
        data: dict[str, Any] = {}
        for key in ("file", "url", "path"):
            value = clean_text(getattr(component, key, ""))
            if value:
                data[key] = value
        return {"type": type_name, "data": data}
    if type_name in {"record", "video", "file", "json", "xml", "forward"}:
        data: dict[str, Any] = {}
        for key in ("file", "url", "name", "content"):
            value = getattr(component, key, None)
            if value not in (None, ""):
                data[key] = _json_safe(value)
        return {"type": type_name, "data": data}
    return None


def _event_image_components(event: Any) -> list[Any]:
    getter = getattr(event, "get_messages", None)
    try:
        value = getter() if callable(getter) else []
    except Exception:  # noqa: BLE001 - adapter events vary
        value = []
    if not isinstance(value, (list, tuple)):
        message_obj = getattr(event, "message_obj", None)
        candidate = getattr(message_obj, "message", None)
        if isinstance(candidate, (list, tuple)):
            value = candidate
    if not isinstance(value, (list, tuple)):
        for attribute in ("chain", "components"):
            candidate = getattr(value, attribute, None)
            if isinstance(candidate, (list, tuple)):
                value = candidate
                break
        else:
            value = []
    return [
        component for component in value if _component_type_name(component) == "image"
    ]


def _merge_image_segment_references(
    target: Mapping[str, Any],
    source: Mapping[str, Any],
    *,
    replace_existing: bool = False,
) -> dict[str, Any]:
    merged = _json_safe(target)
    if not isinstance(merged, dict):
        merged = {}
    target_data = merged.get("data")
    merged_data = dict(target_data) if isinstance(target_data, Mapping) else {}
    source_data = source.get("data")
    if isinstance(source_data, Mapping):
        for key in ("path", "file", "url"):
            value = clean_text(source_data.get(key))
            if value and (replace_existing or not clean_text(merged_data.get(key))):
                merged_data[key] = value
    merged["type"] = clean_text(merged.get("type"), "image")
    merged["data"] = merged_data
    return merged


def _merge_event_image_references(message: Any, event: Any) -> Any:
    merged = normalize_message(message)
    components = _event_image_components(event)
    component_segments = [
        segment
        for component in components
        if (segment := _component_to_segment(component)) is not None
    ]
    if not component_segments:
        return merged
    all_raw_images = _iter_image_segments(merged)
    raw_images = [
        (key, segment)
        for key, segment in all_raw_images
        if clean_text(segment.get("type")).casefold() == "image"
    ]
    if not raw_images:
        # Image components cannot safely be paired with mface/flash segments.
        # Keep their own references rather than copying a neighbouring picture.
        if all_raw_images:
            return merged
        if isinstance(merged, list):
            merged.extend(component_segments)
            return merged
        if isinstance(merged, Mapping):
            return [merged, *component_segments]
        text = clean_text(merged)
        return (
            [_text_segment(text), *component_segments] if text else component_segments
        )
    for (_key, raw_segment), component_segment in zip(
        raw_images,
        component_segments,
        strict=False,
    ):
        replacement = _merge_image_segment_references(raw_segment, component_segment)
        if isinstance(raw_segment, dict):
            raw_segment.clear()
            raw_segment.update(replacement)
    return merged


def extract_message_payload(payload: Mapping[str, Any], event: Any) -> Any:
    message = payload.get("message")
    if isinstance(message, (str, list, dict)):
        return normalize_message(message)
    getter = getattr(event, "get_messages", None)
    components = getter() if callable(getter) else []
    if not isinstance(components, (list, tuple)):
        return ""
    segments = [
        segment
        for component in components
        if (segment := _component_to_segment(component)) is not None
    ]
    return segments


def _payload_value(payload: Mapping[str, Any], *keys: str) -> str:
    for key in keys:
        value = clean_text(payload.get(key))
        if value:
            return value
    return ""


def _iter_image_segments(message: Any) -> list[tuple[str, Mapping[str, Any]]]:
    if isinstance(message, list):
        return [
            (str(index), segment)
            for index, segment in enumerate(message)
            if isinstance(segment, Mapping)
            and clean_text(segment.get("type")).casefold() in _IMAGE_SEGMENT_TYPES
        ]
    if (
        isinstance(message, Mapping)
        and clean_text(message.get("type")).casefold() in _IMAGE_SEGMENT_TYPES
    ):
        return [("root", message)]
    return []


def _segment_for_key(message: Any, key: str) -> dict[str, Any] | None:
    if key == "root":
        return message if isinstance(message, dict) else None
    if not isinstance(message, list) or not key.isdigit():
        return None
    index = int(key)
    if index < 0 or index >= len(message):
        return None
    segment = message[index]
    return segment if isinstance(segment, dict) else None


def _cached_image_segments(message: Any) -> list[dict[str, Any]]:
    segments: list[dict[str, Any]] = []
    for _key, segment in _iter_image_segments(message):
        data = segment.get("data")
        data_map = data if isinstance(data, Mapping) else {}
        if clean_text(data_map.get("file")).startswith("base64://"):
            segments.append(_json_safe(segment))
    return segments


def _message_size(message: Any) -> int:
    return len(
        json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )


def _message_to_text(message: Any) -> str:
    if isinstance(message, str):
        return re.sub(
            r"\[CQ:([a-z_]+)[^\]]*\]", lambda match: f"[{match.group(1)}]", message
        ).strip()
    if isinstance(message, list):
        parts = [_message_to_text(item) for item in message]
        return "".join(part for part in parts if part)
    if not isinstance(message, Mapping):
        return clean_text(message)
    segment_type = clean_text(message.get("type")).casefold()
    data = message.get("data")
    if not isinstance(data, Mapping):
        data = message
    if segment_type in {"text", "plain"}:
        return clean_text(data.get("text"))
    labels = {
        "image": "[图片]",
        "flash": "[闪照]",
        "mface": "[表情图片]",
        "record": "[语音]",
        "video": "[视频]",
        "file": "[文件]",
        "json": "[小程序]",
        "xml": "[卡片]",
        "forward": "[合并转发]",
        "at": "[@用户]",
        "face": "[表情]",
    }
    return labels.get(segment_type, f"[{segment_type or '未知消息'}]")


def _text_segment(text: str) -> dict[str, Any]:
    return {"type": "text", "data": {"text": text}}


def _static_reply_text(segment: Mapping[str, Any]) -> str:
    data = segment.get("data")
    data_map = data if isinstance(data, Mapping) else {}
    preview = clean_text(data_map.get("text"))
    return f"{_STATIC_REPLY_LABEL} {preview}" if preview else _STATIC_REPLY_LABEL


def sanitize_recall_message(message: Any) -> Any:
    """Replace active reply segments so a recalled message cannot point to an expired ID."""

    if isinstance(message, str):
        return re.sub(r"\[CQ:reply(?:,[^\]]*)?\]", _STATIC_REPLY_LABEL, message)
    if isinstance(message, list):
        sanitized: list[Any] = []
        for segment in message:
            if (
                isinstance(segment, Mapping)
                and clean_text(segment.get("type")).casefold() == "reply"
            ):
                sanitized.append(_text_segment(_static_reply_text(segment)))
            else:
                sanitized.append(segment)
        return sanitized
    if (
        isinstance(message, Mapping)
        and clean_text(message.get("type")).casefold() == "reply"
    ):
        return _text_segment(_static_reply_text(message))
    return message


def _message_with_header(header: str, message: Any) -> Any:
    """Prepend recall metadata while keeping the result as one QQ message."""

    prefix = f"{header}\n\n"
    if isinstance(message, str):
        return f"{prefix}{message}" if message else header
    if isinstance(message, list):
        return [_text_segment(prefix), *message] if message else header
    if isinstance(message, Mapping):
        return [_text_segment(prefix), dict(message)]
    text = clean_text(message)
    return f"{prefix}{text}" if text else header
