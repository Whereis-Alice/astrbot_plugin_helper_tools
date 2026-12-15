from __future__ import annotations

from typing import Any

from astrbot.api import FunctionTool
from astrbot.core.agent.run_context import ContextWrapper
from astrbot.core.astr_agent_context import AstrAgentContext
from pydantic import Field
from pydantic.dataclasses import dataclass as pydantic_dataclass

from ..helper_utils import clean_text
from ..payqr_service import PAYQR_TOOL_NAME
from ..steam_service import STEAM_TOOL_NAME
from ..tool_definitions import ToolResult, _bool_arg, _missing_event, _tool_event
from ..voice_service import VOICE_TOOL_NAME


@pydantic_dataclass
class PaymentQRTool(FunctionTool[AstrAgentContext]):
    plugin: Any = Field(default=None, repr=False)
    name: str = PAYQR_TOOL_NAME
    description: str = (
        "当对话涉及没钱、打钱、转账、赞助、请客、收款等场景时，发送已配置的收款码图片。"
    )
    parameters: dict[str, Any] = Field(
        default_factory=lambda: {
            "type": "object",
            "properties": {},
            "required": [],
        }
    )

    async def call(
        self, context: ContextWrapper[AstrAgentContext], **kwargs: Any
    ) -> str:
        if self.plugin is None:
            return "收款码工具未绑定插件实例。"
        event = _tool_event(context)
        if event is None:
            return _missing_event()
        return await self.plugin.payqr.send_to_event(event)


@pydantic_dataclass
class Anime1UpdatesTool(FunctionTool[AstrAgentContext]):
    plugin: Any = Field(default=None, repr=False)
    name: str = "get_anime1_updates"
    description: str = (
        "获取 Anime1 番剧剧集更新列表，支持缓存、时间范围、关键词和数量限制。"
    )
    parameters: dict[str, Any] = Field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "use_cache": {
                    "type": "boolean",
                    "description": "是否优先使用本地缓存；false 会立即刷新远端列表。",
                    "default": True,
                },
                "time_range": {
                    "type": "string",
                    "description": "时间范围：年、月、周、日、全部，也可留空。",
                    "default": "",
                },
                "query": {
                    "type": "string",
                    "description": "按番剧标题或 Anime1 ID 过滤。",
                },
                "limit": {
                    "type": "number",
                    "description": "返回数量限制；小于等于 0 时使用配置默认值。",
                    "default": 20,
                },
            },
        }
    )

    async def call(
        self, context: ContextWrapper[AstrAgentContext], **kwargs: Any
    ) -> str:
        if self.plugin is None:
            return "Anime1 工具未绑定插件实例。"
        limit = kwargs.get("limit")
        try:
            parsed_limit = int(limit) if limit is not None else None
        except (TypeError, ValueError):
            parsed_limit = None
        return await self.plugin.anime1.get_updates(
            use_cache=_bool_arg(kwargs.get("use_cache"), True),
            time_range=clean_text(kwargs.get("time_range")),
            query=clean_text(kwargs.get("query")),
            limit=parsed_limit,
        )


@pydantic_dataclass
class Anime1WatchURLTool(FunctionTool[AstrAgentContext]):
    plugin: Any = Field(default=None, repr=False)
    name: str = "get_anime1_watch_url"
    description: str = "根据 Anime1 条目 ID 获取观看地址。"
    parameters: dict[str, Any] = Field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "anime_id": {
                    "type": "string",
                    "description": "Anime1 条目 ID。",
                },
            },
            "required": ["anime_id"],
        }
    )

    async def call(
        self, context: ContextWrapper[AstrAgentContext], **kwargs: Any
    ) -> str:
        if self.plugin is None:
            return "Anime1 观看地址工具未绑定插件实例。"
        return await self.plugin.anime1.get_watch_url(kwargs.get("anime_id"))


@pydantic_dataclass
class RandomVoiceTool(FunctionTool[AstrAgentContext]):
    plugin: Any = Field(default=None, repr=False)
    name: str = VOICE_TOOL_NAME
    description: str = "发送一条配置好的随机语音；默认可用于哈基米语音，也可在配置中换成其它随机语音 API。"
    parameters: dict[str, Any] = Field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "reason": {
                    "type": "string",
                    "description": "触发发送的简短原因，可留空。",
                },
            },
        }
    )

    async def call(
        self, context: ContextWrapper[AstrAgentContext], **kwargs: Any
    ) -> str:
        if self.plugin is None:
            return "随机语音工具未绑定插件实例。"
        event = _tool_event(context)
        if event is None:
            return _missing_event()
        return await self.plugin.voice.send_to_event(event)


@pydantic_dataclass
class SteamSearchTool(FunctionTool[AstrAgentContext]):
    plugin: Any = Field(default=None, repr=False)
    name: str = STEAM_TOOL_NAME
    description: str = "查询 Steam 游戏信息，支持 AppID、商店链接或关键词搜索，可返回封面图给模型查看。"
    parameters: dict[str, Any] = Field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Steam AppID、商店链接或游戏关键词。",
                },
                "return_image": {
                    "type": "boolean",
                    "description": "是否返回 Steam 封面图片内容给模型查看。",
                    "default": False,
                },
            },
            "required": ["query"],
        }
    )

    async def call(
        self, context: ContextWrapper[AstrAgentContext], **kwargs: Any
    ) -> ToolResult:
        if self.plugin is None:
            return "Steam 工具未绑定插件实例。"
        return await self.plugin.steam.query_game(
            query=clean_text(kwargs.get("query")),
            return_image=_bool_arg(kwargs.get("return_image"), False),
        )
