from __future__ import annotations

from typing import Any

from astrbot.api import FunctionTool
from astrbot.core.agent.run_context import ContextWrapper
from astrbot.core.astr_agent_context import AstrAgentContext
from pydantic import Field
from pydantic.dataclasses import dataclass as pydantic_dataclass

from ..bot_profile_service import BOT_PROFILE_TOOL_NAME
from ..helper_utils import clean_text
from ..poke_service import POKE_TOOL_NAME
from ..qq_features import (
    ALLOWED_AVATAR_SIZES,
    DEFAULT_AVATAR_SIZE,
    QQ_AVATAR_TOOL_NAME,
    QQ_GROUP_INFO_TOOL_NAME,
    QQ_GROUP_MEMBER_LIST_TOOL_NAME,
    QQ_GROUP_MEMBER_TOOL_NAME,
    QQ_PROFILE_TOOL_NAME,
)
from ..qq_like_service import QQ_LIKE_TOOL_NAME
from ..qq_status import USER_STATUS_RULE
from ..tool_definitions import ToolResult, _bool_arg, _missing_event, _tool_event


@pydantic_dataclass
class QQAvatarTool(FunctionTool[AstrAgentContext]):
    plugin: Any = Field(default=None, repr=False)
    name: str = QQ_AVATAR_TOOL_NAME
    description: str = (
        "获取 QQ 用户头像；可在模型支持图片输入时把头像图片内容一并返回。"
    )
    parameters: dict[str, Any] = Field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "qq_id": {
                    "type": "string",
                    "description": "目标 QQ 号；留空时尝试使用当前消息发送者或被 @ 用户。",
                },
                "size": {
                    "type": "string",
                    "description": "头像尺寸。",
                    "enum": list(ALLOWED_AVATAR_SIZES),
                    "default": DEFAULT_AVATAR_SIZE,
                },
                "return_image": {
                    "type": "boolean",
                    "description": "是否返回图片内容给模型查看。",
                    "default": True,
                },
            },
        }
    )

    async def call(
        self, context: ContextWrapper[AstrAgentContext], **kwargs: Any
    ) -> ToolResult:
        if self.plugin is None:
            return "QQ 头像工具未绑定插件实例。"
        return await self.plugin.qq.get_avatar_result(
            event=_tool_event(context),
            qq_id=clean_text(kwargs.get("qq_id")),
            size=clean_text(kwargs.get("size")),
            return_image=_bool_arg(kwargs.get("return_image"), True),
        )


@pydantic_dataclass
class QQGroupMemberTool(FunctionTool[AstrAgentContext]):
    plugin: Any = Field(default=None, repr=False)
    name: str = QQ_GROUP_MEMBER_TOOL_NAME
    description: str = (
        "获取 QQ 群成员信息，包括 QQ号、QQ名、群昵称、群身份、群等级、群专属头衔，"
        "并尝试通过用户状态专用接口查询当前状态。" + USER_STATUS_RULE
    )
    parameters: dict[str, Any] = Field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "qq_id": {
                    "type": "string",
                    "description": "目标 QQ 号；留空时尝试使用当前消息发送者或被 @ 用户。",
                },
                "group_id": {
                    "type": "string",
                    "description": "群号；留空时使用当前群聊。",
                },
            },
        }
    )

    async def call(
        self, context: ContextWrapper[AstrAgentContext], **kwargs: Any
    ) -> str:
        if self.plugin is None:
            return "QQ群成员信息工具未绑定插件实例。"
        return await self.plugin.qq.get_group_member_result(
            event=_tool_event(context),
            qq_id=clean_text(kwargs.get("qq_id")),
            group_id=clean_text(kwargs.get("group_id")),
        )


@pydantic_dataclass
class QQGroupMemberListTool(FunctionTool[AstrAgentContext]):
    plugin: Any = Field(default=None, repr=False)
    name: str = QQ_GROUP_MEMBER_LIST_TOOL_NAME
    description: str = (
        "获取 QQ 群成员列表。结果含群名称、QQ号、QQ昵称、群昵称、群身份、群等级、"
        "专属头衔以及 OneBot 可提供的成员字段；支持按 QQ号、昵称、群昵称或头衔筛选和分页。"
        "此列表不查询成员当前在线/展示状态，不能根据最后发言时间推断；需要时请用单人资料工具。"
    )
    parameters: dict[str, Any] = Field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "group_id": {
                    "type": "string",
                    "description": "群号；留空时使用当前 QQ 群聊。",
                },
                "keyword": {
                    "type": "string",
                    "description": "可选筛选词，可匹配 QQ号、QQ昵称、群昵称、头衔、身份或群等级。",
                },
                "offset": {
                    "type": "integer",
                    "description": "从第几名匹配成员开始，默认 0。需要继续读取时使用上一次结果提示的 offset。",
                    "default": 0,
                    "minimum": 0,
                },
                "limit": {
                    "type": "integer",
                    "description": "本次最多返回多少名成员。实际最大值受插件配置限制。",
                },
                "include_group_info": {
                    "type": "boolean",
                    "description": "是否额外读取群名称和基础群资料。",
                    "default": True,
                },
            },
        }
    )

    async def call(
        self, context: ContextWrapper[AstrAgentContext], **kwargs: Any
    ) -> str:
        if self.plugin is None:
            return "QQ群成员列表工具未绑定插件实例。"
        return await self.plugin.qq.get_group_member_list_result(
            event=_tool_event(context),
            group_id=clean_text(kwargs.get("group_id")),
            keyword=clean_text(kwargs.get("keyword")),
            offset=kwargs.get("offset", 0),
            limit=kwargs.get("limit"),
            include_group_info=_bool_arg(kwargs.get("include_group_info"), True),
        )


@pydantic_dataclass
class QQGroupInfoTool(FunctionTool[AstrAgentContext]):
    plugin: Any = Field(default=None, repr=False)
    name: str = QQ_GROUP_INFO_TOOL_NAME
    description: str = (
        "获取 QQ 群详情。包括群名称、群号、备注、建群时间、等级、人数上限，"
        "可选附带群头像供视觉模型查看，并可汇总群成员身份、头衔、管理人员、群荣誉和 @全体成员配额等 OneBot 可用信息。"
        "此工具不提供群成员当前在线/展示状态。"
    )
    parameters: dict[str, Any] = Field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "group_id": {
                    "type": "string",
                    "description": "群号；留空时使用当前 QQ 群聊。",
                },
                "include_member_statistics": {
                    "type": "boolean",
                    "description": "是否读取成员列表并汇总身份、管理员、群昵称和头衔统计。",
                    "default": True,
                },
                "include_honors": {
                    "type": "boolean",
                    "description": "是否读取群荣誉，例如龙王、群聊之火和群聊炽焰。",
                    "default": True,
                },
                "include_at_all_remain": {
                    "type": "boolean",
                    "description": "是否读取当前账号在本群的 @全体成员可用次数。",
                    "default": True,
                },
                "include_avatar": {
                    "type": "boolean",
                    "description": "是否附带 QQ 群头像 URL 或图片内容。",
                    "default": True,
                },
                "return_image": {
                    "type": "boolean",
                    "description": "是否下载群头像并将图片内容交给模型查看。",
                    "default": True,
                },
            },
        }
    )

    async def call(
        self, context: ContextWrapper[AstrAgentContext], **kwargs: Any
    ) -> ToolResult:
        if self.plugin is None:
            return "QQ群详情工具未绑定插件实例。"
        return await self.plugin.qq.get_group_info_result(
            event=_tool_event(context),
            group_id=clean_text(kwargs.get("group_id")),
            include_member_statistics=_bool_arg(
                kwargs.get("include_member_statistics"),
                True,
            ),
            include_honors=_bool_arg(kwargs.get("include_honors"), True),
            include_at_all_remain=_bool_arg(
                kwargs.get("include_at_all_remain"),
                True,
            ),
            include_avatar=_bool_arg(kwargs.get("include_avatar"), True),
            return_image=_bool_arg(kwargs.get("return_image"), True),
        )


@pydantic_dataclass
class QQProfileTool(FunctionTool[AstrAgentContext]):
    plugin: Any = Field(default=None, repr=False)
    name: str = QQ_PROFILE_TOOL_NAME
    description: str = (
        "查询 QQ 用户资料和当前群资料，整合头像、QQ名、签名、群名片、群身份、等级等信息，"
        "并尝试通过用户状态专用接口查询当前状态。" + USER_STATUS_RULE
    )
    parameters: dict[str, Any] = Field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "qq_id": {
                    "type": "string",
                    "description": "目标 QQ 号；留空时尝试使用当前消息发送者或被 @ 用户。",
                },
                "group_id": {
                    "type": "string",
                    "description": "群号；留空时使用当前群聊。",
                },
                "include_avatar": {
                    "type": "boolean",
                    "description": "是否附带头像 URL 或图片内容。",
                    "default": True,
                },
                "return_image": {
                    "type": "boolean",
                    "description": "是否返回头像图片内容给模型查看。",
                    "default": True,
                },
            },
        }
    )

    async def call(
        self, context: ContextWrapper[AstrAgentContext], **kwargs: Any
    ) -> ToolResult:
        if self.plugin is None:
            return "QQ 资料工具未绑定插件实例。"
        return await self.plugin.qq.get_profile_result(
            event=_tool_event(context),
            qq_id=clean_text(kwargs.get("qq_id")),
            group_id=clean_text(kwargs.get("group_id")),
            include_avatar=_bool_arg(kwargs.get("include_avatar"), True),
            return_image=_bool_arg(kwargs.get("return_image"), True),
        )


@pydantic_dataclass
class PokeQQUserTool(FunctionTool[AstrAgentContext]):
    plugin: Any = Field(default=None, repr=False)
    name: str = POKE_TOOL_NAME
    description: str = (
        "在当前 QQ 群聊或私聊中戳一戳指定 QQ 用户。仅在确实适合主动互动时调用，"
        "不要重复调用或用来骚扰用户。"
    )
    parameters: dict[str, Any] = Field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "user_id": {
                    "type": "string",
                    "description": "要戳的用户 QQ 号，必须是纯数字。",
                },
                "times": {
                    "type": "integer",
                    "description": "戳一戳次数，默认 1 次，并受插件配置上限限制。",
                    "default": 1,
                    "minimum": 1,
                },
            },
            "required": ["user_id"],
        }
    )

    async def call(
        self, context: ContextWrapper[AstrAgentContext], **kwargs: Any
    ) -> str:
        if self.plugin is None:
            return "戳一戳工具未绑定插件实例。"
        event = _tool_event(context)
        if event is None:
            return _missing_event()
        return await self.plugin.poke.poke_from_tool(
            event,
            kwargs.get("user_id"),
            kwargs.get("times", 1),
        )


@pydantic_dataclass
class SendQQProfileLikeTool(FunctionTool[AstrAgentContext]):
    plugin: Any = Field(default=None, repr=False)
    name: str = QQ_LIKE_TOOL_NAME
    description: str = (
        "给指定 QQ 用户的名片点赞。适合在用户表达想被点赞、或命令点赞失败需要补点时主动调用，"
        "不要重复刷赞或用来骚扰。默认关闭，需在配置中显式启用。"
    )
    parameters: dict[str, Any] = Field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "user_id": {
                    "type": "string",
                    "description": "要点赞的用户 QQ 号，必须是纯数字。",
                },
                "times": {
                    "type": "integer",
                    "description": "本次尝试的点赞个数，可自行选择 1 至 50，不受自动点赞默认次数限制；不填则按好友/陌生人配置。分批提交，QQ 拒绝时停止，不能保证实际到账。",
                    "minimum": 1,
                    "maximum": 50,
                },
            },
            "required": ["user_id"],
        }
    )

    async def call(
        self, context: ContextWrapper[AstrAgentContext], **kwargs: Any
    ) -> str:
        if self.plugin is None:
            return "QQ 名片点赞工具未绑定插件实例。"
        event = _tool_event(context)
        if event is None:
            return _missing_event()
        return await self.plugin.qq_like.like_from_tool(
            event,
            kwargs.get("user_id"),
            kwargs.get("times"),
        )


@pydantic_dataclass
class BotQQProfileTool(FunctionTool[AstrAgentContext]):
    plugin: Any = Field(default=None, repr=False)
    name: str = BOT_PROFILE_TOOL_NAME
    description: str = "管理员会话可用：修改 bot 的 QQ 昵称、签名、状态、头像，或同步当前人格。默认关闭，需要在配置中显式启用。"
    parameters: dict[str, Any] = Field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "description": "操作：nickname、signature、status、avatar、sync_persona。",
                },
                "value": {
                    "type": "string",
                    "description": "操作值，如昵称、签名、状态名、头像 URL 或人格名。",
                },
            },
            "required": ["action"],
        }
    )

    async def call(
        self, context: ContextWrapper[AstrAgentContext], **kwargs: Any
    ) -> str:
        if self.plugin is None:
            return "Bot QQ 资料工具未绑定插件实例。"
        event = _tool_event(context)
        if event is None:
            return _missing_event()
        return await self.plugin.bot_profile.handle_tool(
            event=event,
            action=clean_text(kwargs.get("action")),
            value=clean_text(kwargs.get("value")),
        )
