from __future__ import annotations

import base64
from collections.abc import Awaitable
from typing import Any

from astrbot.api import logger
from astrbot.core.agent.message import TextPart
from astrbot.core.agent.run_context import ContextWrapper
from astrbot.core.astr_agent_context import AstrAgentContext
from mcp.types import CallToolResult, ImageContent, TextContent

from .chat_history_auto_recall import AUTO_RECALL_MARKER
from .chat_history_service import CHAT_HISTORY_TOOL_RESULT_MARKER
from .helper_utils import cfg, clean_text, read_bool
from .onebot_compat import is_unsupported_action_error, onebot_error_info
from .twitter_service import (
    TWITTER_CONTEXT_PREFIX,
    TWITTER_TOOL_IMAGE_MARKERS,
    TwitterContext,
    TwitterResult,
)
from .wake_service import EMPTY_WAKE_PROMPT_MARKER
from .web_browser_service import WEB_BROWSER_RESULT_MARKER, WebPageResult

PLUGIN_ID = "astrbot_plugin_helper_tools"
PLUGIN_VERSION = "2.8.2"

ToolResult = str | CallToolResult
_POKE_SYNTHETIC_CONTEXT_MARKER = "[戳一戳插件内部命令]"
_TEMPORARY_TOOL_RESULT_MARKERS = (
    EMPTY_WAKE_PROMPT_MARKER,
    WEB_BROWSER_RESULT_MARKER,
    TWITTER_CONTEXT_PREFIX,
    CHAT_HISTORY_TOOL_RESULT_MARKER,
    AUTO_RECALL_MARKER,
    *TWITTER_TOOL_IMAGE_MARKERS,
)


def _tool_event(context: ContextWrapper[AstrAgentContext]) -> Any:
    return getattr(context.context, "event", None)


def _missing_event() -> str:
    return "当前工具需要在一次消息会话中调用，但没有读取到事件上下文。"


def _bool_arg(value: Any, default: bool) -> bool:
    return read_bool(value, default)


def _join_command_terms(*values: Any) -> str:
    return " ".join(item for value in values if (item := clean_text(value)))


def _module_enabled(config: Any, module: str, default: bool = True) -> bool:
    return read_bool(cfg(config, module, "enabled", default), default)


def _module_commands_enabled(config: Any, module: str, default: bool = True) -> bool:
    return _module_enabled(config, module, default) and read_bool(
        cfg(config, module, "commands_enabled", default),
        default,
    )


_ONEBOT_UNSUPPORTED_HINT = "当前 OneBot 协议端（LLOneBot / NapCat / Lagrange / go-cqhttp 等）没有提供可用的接口"


def _friendly_onebot_error(label: str, exc: BaseException) -> str:
    """把 OneBot 相关调用的裸异常转成中文提示，避免异常堆栈直接暴露给用户。"""

    retcode, message = onebot_error_info(exc)
    detail = clean_text(message) or clean_text(str(exc)) or exc.__class__.__name__
    if is_unsupported_action_error(exc):
        return f"{label}失败：{_ONEBOT_UNSUPPORTED_HINT}。（{detail}）"
    if retcode is not None:
        return f"{label}失败：{detail}（retcode={retcode}）"
    return f"{label}失败：{detail}"


async def _guarded_text(label: str, awaitable: Awaitable[str]) -> str:
    """等待服务层返回文本，并把意外异常转成友好提示而不是裸堆栈。"""

    try:
        return await awaitable
    except Exception as exc:  # noqa: BLE001 - 各协议端异常类型不统一
        logger.warning("[%s] %s 失败: %r", PLUGIN_ID, label, exc)
        return _friendly_onebot_error(label, exc)


def _record_dashboard_activity(
    plugin: Any,
    module: str,
    action: str,
    *,
    status: str = "success",
    detail: str = "",
    event: Any = None,
) -> None:
    """Write a non-sensitive Dashboard record when the optional page is available."""

    recorder = getattr(getattr(plugin, "webui", None), "record_activity", None)
    if callable(recorder):
        recorder(module, action, status=status, detail=detail, event=event)


def _mark_content_part_temporary(part: Any) -> Any:
    mark_as_temp = getattr(part, "mark_as_temp", None)
    if callable(mark_as_temp):
        mark_as_temp()
    return part


def _request_has_text_marker(request: Any, marker: str) -> bool:
    if marker in clean_text(getattr(request, "prompt", "")):
        return True
    if marker in clean_text(getattr(request, "system_prompt", "")):
        return True
    parts = getattr(request, "extra_user_content_parts", None)
    if not isinstance(parts, list):
        return False
    return any(marker in clean_text(getattr(part, "text", "")) for part in parts)


def _append_reply_media_marker(request: Any, marker: str) -> None:
    """Put image provenance in a non-persistent request field when possible."""

    if _request_has_text_marker(request, marker):
        return

    system_prompt = getattr(request, "system_prompt", None)
    if isinstance(system_prompt, str):
        request.system_prompt = f"{system_prompt}\n\n{marker}".strip()
        return

    parts = getattr(request, "extra_user_content_parts", None)
    if isinstance(parts, list):
        parts.append(_mark_content_part_temporary(TextPart(text=marker)))
        return

    original_prompt = clean_text(getattr(request, "prompt", ""))
    request.prompt = f"{original_prompt}\n\n{marker}".strip()


def _web_browser_tool_result(result: WebPageResult) -> ToolResult:
    content: list[Any] = [TextContent(type="text", text=result.render())]
    if result.screenshot:
        content.append(
            ImageContent(
                type="image",
                data=base64.b64encode(result.screenshot).decode("ascii"),
                mimeType=result.screenshot_mime_type,
            )
        )
    return CallToolResult(content=content, isError=False)


def _twitter_tool_result(context: TwitterContext) -> ToolResult:
    if not context.images:
        return context.text
    content: list[Any] = [TextContent(type="text", text=context.text)]
    for index, image in enumerate(context.images, start=1):
        if image.data is None:
            continue
        if image.caption:
            content.append(
                TextContent(
                    type="text",
                    text=f"[X/Twitter 图片 {index} 来源] {image.caption}",
                )
            )
        content.append(
            ImageContent(
                type="image",
                data=base64.b64encode(image.data).decode("ascii"),
                mimeType=image.mime_type,
            )
        )
    return CallToolResult(content=content, isError=False)


def _int_arg(value: Any, default: int | None = None) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


async def _twitter_result_for_tool(
    plugin: Any,
    context: ContextWrapper[AstrAgentContext],
    result: TwitterResult,
    *,
    return_images: bool,
    send_images: bool,
    max_images: int | None,
) -> ToolResult:
    sent_message = ""
    if send_images:
        event = _tool_event(context)
        if event is None:
            return _missing_event()
        sent_message = await plugin.twitter.send_images_to_event(
            event,
            result,
            max_images=max_images,
        )
    output = await plugin.twitter.context_from_result(
        result,
        include_images=return_images,
        max_images=max_images,
    )
    if sent_message:
        output = TwitterContext(
            text=f"{output.text}\n图片发送：{sent_message}",
            images=output.images,
        )
    return _twitter_tool_result(output)


def _mark_temporary_tool_results(run_context: Any) -> int:
    """Keep transient tool evidence and internal prompts out of future history."""

    marked_messages = 0
    for message in getattr(run_context, "messages", []):
        content = getattr(message, "content", None)
        if not isinstance(content, list):
            continue
        is_temporary_tool_message = any(
            isinstance(part, TextPart)
            and any(marker in part.text for marker in _TEMPORARY_TOOL_RESULT_MARKERS)
            for part in content
        )
        if not is_temporary_tool_message:
            continue
        for part in content:
            _mark_content_part_temporary(part)
        message._no_save = True
        marked_messages += 1
    return marked_messages
