from __future__ import annotations

from datetime import datetime
from typing import Any

import astrbot.api.message_components as Comp
from astrbot.api import AstrBotConfig, FunctionTool, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, StarTools
from astrbot.core.agent.message import ImageURLPart, TextPart
from astrbot.core.agent.run_context import ContextWrapper
from astrbot.core.agent.tool import ToolSet
from astrbot.core.astr_agent_context import AstrAgentContext
from mcp.types import CallToolResult

from .anime1_service import Anime1Service
from .anti_revoke_service import AntiRevokeService
from .avatar_rotation_service import AvatarRotationService
from .bot_profile_service import BOT_PROFILE_TOOL_NAME, BotProfileService
from .chat_history_auto_recall import (
    AUTO_RECALL_INSTRUCTION,
    AUTO_RECALL_MARKER,
    prepare_auto_recall,
)
from .chat_history_card import ChatHistoryCardRenderer
from .chat_history_service import (
    CHAT_HISTORY_TOOL_NAME,
    CHAT_HISTORY_TOOL_RESULT_MARKER,
    ChatHistorySearchResult,
    ChatHistoryService,
)
from .command_routing import addressed_command, addressed_command_text
from .helper_utils import cfg, clean_text, core_wake_prefixes, read_bool, read_list
from .onebot_compat import (
    is_onebot_platform,
    register_extra_platform_names,
)
from .payqr_service import PAYQR_TOOL_NAME, PayQRService
from .perception_service import (
    PERCEPTION_LOG_FULL,
    PERCEPTION_LOG_OFF,
    EnvironmentPerceptionService,
    request_has_perception_context,
)
from .platform_support import is_qq_official_event
from .poke_service import (
    POKE_SYNTHETIC_COMMAND_EXTRA,
    POKE_TOOL_NAME,
    PokeService,
    is_poke_synthetic_command,
    mark_poke_agent_messages_temporary,
    mark_poke_persona_reply,
    materialize_poke_synthetic_command_sender,
    poke_persona_context_for_event,
)
from .qq_features import (
    ALLOWED_AVATAR_SIZES,
    QQ_AVATAR_TOOL_NAME,
    QQ_GROUP_INFO_TOOL_NAME,
    QQ_GROUP_MEMBER_LIST_TOOL_NAME,
    QQ_GROUP_MEMBER_TOOL_NAME,
    QQ_PROFILE_TOOL_NAME,
    QQService,
    build_qq_avatar_url,
    normalize_avatar_size,
)
from .qq_like_service import QQ_LIKE_TOOL_NAME, QQProfileLikeService
from .reply_media_capture import ReplyMediaCapture
from .reply_media_guard import BOT_REPLY_IMAGE_MARKER, ReplyMediaGuard
from .reply_media_pipeline import ReplyMediaRequestPipeline
from .reply_media_request import annotate_quoted_images
from .steam_service import STEAM_TOOL_NAME, SteamService
from .twitter_service import (
    TWITTER_CONTEXT_PREFIX,
    TWITTER_TOOL_IMAGE_MARKERS,
    X_ACCOUNT_TOOL_NAME,
    X_POST_TOOL_NAME,
    X_RECENT_POSTS_TOOL_NAME,
    X_SEARCH_TOOL_NAME,
    TwitterContext,
    TwitterError,
    TwitterService,
    request_has_twitter_context,
)
from .voice_service import VOICE_TOOL_NAME, VoiceService
from .wake_service import EMPTY_WAKE_PROMPT_MARKER, WakeService
from .wallpaper_service import WallpaperService
from .web_browser_service import (
    WEB_BROWSER_RESULT_MARKER,
    WEB_BROWSER_TOOL_NAME,
    WebBrowserService,
)
from .webui_service import HelperToolsDashboard

from .tool_definitions import (
    PLUGIN_ID,
    PLUGIN_VERSION,
    ToolResult,
    _POKE_SYNTHETIC_CONTEXT_MARKER,
    _TEMPORARY_TOOL_RESULT_MARKERS,
    _append_reply_media_marker,
    _friendly_onebot_error,
    _guarded_text,
    _int_arg,
    _join_command_terms,
    _mark_content_part_temporary,
    _mark_temporary_tool_results,
    _module_commands_enabled,
    _module_enabled,
    _record_dashboard_activity,
    _request_has_text_marker,
    _twitter_result_for_tool,  # noqa: F401 - compatibility import for extensions
    _twitter_tool_result,  # noqa: F401 - compatibility import for extensions
)
from .tools import (
    Anime1UpdatesTool,
    Anime1WatchURLTool,
    BotQQProfileTool,
    FindXAccountTool,
    GetXPostTool,
    GetXRecentPostsTool,
    PaymentQRTool,
    PokeQQUserTool,
    QQAvatarTool,
    QQGroupInfoTool,
    QQGroupMemberListTool,
    QQGroupMemberTool,
    QQProfileTool,
    RandomVoiceTool,
    SearchCurrentGroupChatHistoryTool,
    SearchXPostsTool,
    SendQQProfileLikeTool,
    SteamSearchTool,
    WebBrowserTool,
)


class HelperToolsPlugin(Star):
    """LLM-callable non-media helper tools for AstrBot.

    Bilibili parsing and quoted rich-card hydration live in the standalone
    ``astrbot_plugin_bilibili_card_parser`` plugin to avoid duplicate hooks.
    """

    def __init__(
        self,
        context: Context,
        config: AstrBotConfig | dict[str, Any] | None = None,
    ) -> None:
        super().__init__(context, config)
        # ``AstrBotConfig`` implements mapping semantics but an empty config is
        # still a valid object.  Do not replace it with a plain dict: doing so
        # would make Dashboard saves silently skip AstrBot's persistence hook.
        self.config = config if config is not None else {}
        self.data_dir = StarTools.get_data_dir(PLUGIN_ID)
        self._sync_onebot_platform_names()

        self.qq = QQService(self.config)
        self.qq_like = QQProfileLikeService(self.config)
        self.anime1 = Anime1Service(self.config, self.data_dir)
        self.payqr = PayQRService(self.config, self.data_dir)
        self.voice = VoiceService(self.config, self.data_dir, self.context)
        self.steam = SteamService(self.config, self.context)
        self.bot_profile = BotProfileService(self.config, self.context, self.data_dir)
        self.avatar_rotation = AvatarRotationService(self.config, self.data_dir, self.context)
        self.perception = EnvironmentPerceptionService(self.config)
        self.anti_revoke = AntiRevokeService(self.config, self.data_dir)
        self.chat_history = ChatHistoryService(self.config, self.data_dir)
        self.chat_history_card = ChatHistoryCardRenderer()
        self.reply_media_guard = ReplyMediaGuard(self.config, self.data_dir)
        self.reply_media_capture = ReplyMediaCapture(
            self.context,
            self.reply_media_guard.remember_outgoing_images,
            lambda: self.enabled() and self.reply_media_guard.enabled(),
        )
        self.reply_media_request_pipeline = ReplyMediaRequestPipeline(
            lambda event, request: self.reply_media_llm_request_context_handler(event, request, _final=True),
        )
        self.wake = WakeService(self.config, self.context)
        self.wallpaper = WallpaperService(self.config, self.data_dir, self.context)
        self.poke = PokeService(self.config, self.data_dir, self.context)
        self.web_browser = WebBrowserService(self.config)
        self.twitter = TwitterService(self.config, self.data_dir)
        self.webui = HelperToolsDashboard(self, version=PLUGIN_VERSION)
        self.webui.register()

        # Keep the concrete tool instances so WebUI settings can update their
        # active state without replacing unrelated tools from other plugins.
        self._registered_llm_tools = self._build_tools()
        self.context.add_llm_tools(*self._registered_llm_tools)

    async def initialize(self) -> None:
        self._sync_onebot_platform_names()
        self._attach_anti_revoke_bots()
        await self.reply_media_capture.start()
        await self.reply_media_request_pipeline.start()
        await self.anime1.start()
        if self.enabled():
            await self.avatar_rotation.start()
            await self.poke.start()
            await self.anti_revoke.start()
        _record_dashboard_activity(
            self,
            "webui",
            "插件初始化",
            detail="辅助工具插件已完成初始化。",
        )
        logger.info("[%s] initialized", PLUGIN_ID)

    @filter.on_platform_loaded(priority=100001)
    async def reply_media_platform_loaded_handler(self) -> None:
        """Attach message observers after startup or platform reload."""
        self._attach_anti_revoke_bots()
        await self.reply_media_capture.start()

    def _attach_anti_revoke_bots(self) -> None:
        """Install pre-delete capture before the first group event arrives."""

        if not self.enabled() or not self.anti_revoke.enabled():
            return
        manager = getattr(self.context, "platform_manager", None)
        for platform in getattr(manager, "platform_insts", ()) or ():
            try:
                metadata = platform.meta()
                if not is_onebot_platform(getattr(metadata, "name", "")):
                    continue
                self.anti_revoke.attach_bot(getattr(platform, "bot", None))
            except Exception as exc:  # noqa: BLE001 - adapters expose different runtime shapes
                logger.debug("[%s] skipped anti-revoke bot attach: %r", PLUGIN_ID, exc)

    async def terminate(self) -> None:
        await self.reply_media_capture.stop()
        await self.reply_media_request_pipeline.stop()
        self.chat_history.close()
        await self.twitter.close()
        await self.web_browser.close()
        await self.avatar_rotation.stop()
        await self.poke.stop()
        await self.anti_revoke.stop()
        await self.anime1.stop()
        await self.wake.stop()
        _record_dashboard_activity(
            self,
            "webui",
            "插件停止",
            detail="辅助工具插件正在停止。",
        )
        logger.info("[%s] terminated", PLUGIN_ID)

    def enabled(self) -> bool:
        return read_bool(cfg(self.config, "general", "enabled", True), True)

    def onebot_platform_names(self) -> list[str]:
        """额外的 OneBot v11 协议端平台名（适配器 ID），来自 general 配置段。"""

        return read_list(cfg(self.config, "general", "onebot_platform_names", []), [])

    def _sync_onebot_platform_names(self) -> frozenset[str]:
        """把配置里的额外平台名注册进 onebot_compat，配置热重载后可直接重放。"""

        names = register_extra_platform_names(self.onebot_platform_names())
        if names:
            logger.info(
                "[%s] extra OneBot platform names: %s",
                PLUGIN_ID,
                ", ".join(sorted(names)),
            )
        return names

    @filter.event_message_type(filter.EventMessageType.ALL, priority=100001)
    async def anti_revoke_event_handler(self, event: AstrMessageEvent) -> None:
        """Cache OneBot group messages and handle group recall notices."""

        capture = getattr(self, "reply_media_capture", None)
        if capture is not None:
            capture.observe_event(event)
        if (
            not self.enabled()
            or not self.anti_revoke.enabled()
            or is_poke_synthetic_command(event)
            or is_qq_official_event(event)
        ):
            return
        try:
            await self.anti_revoke.handle_event(event)
        except Exception as exc:  # noqa: BLE001 - raw adapter payloads vary
            logger.warning("[%s] anti-revoke event handling failed: %r", PLUGIN_ID, exc)

    def _message_has_command_address(self, event: AstrMessageEvent) -> bool:
        return addressed_command_text(
            event, core_wake_prefixes(self.context, [], event=event)
        ) is not None

    def _addressed_command_body(self, event: AstrMessageEvent) -> str:
        return addressed_command_text(
            event, core_wake_prefixes(self.context, [], event=event)
        ) or ""

    def _tool_active(self, module: str, default: bool = True) -> bool:
        return self.enabled() and _module_enabled(self.config, module, default) and read_bool(
            cfg(self.config, module, "llm_tool_enabled", default),
            default,
        )

    def _web_browser_tool_active(self) -> bool:
        return (
            self.enabled()
            and _module_enabled(self.config, "web_browser", False)
            and read_bool(cfg(self.config, "web_browser", "llm_tool_enabled", True), True)
        )

    def _twitter_commands_enabled(self) -> bool:
        return (
            self.enabled()
            and _module_enabled(self.config, "twitter", False)
            and self.twitter.commands_enabled()
        )


    def _build_tools(self) -> list[FunctionTool[AstrAgentContext]]:
        return [
            QQAvatarTool(plugin=self, active=self._tool_active("qq_avatar")),
            QQGroupMemberTool(plugin=self, active=self._tool_active("qq_member")),
            QQGroupMemberListTool(plugin=self, active=self._tool_active("qq_member")),
            QQGroupInfoTool(plugin=self, active=self._tool_active("qq_member")),
            QQProfileTool(plugin=self, active=self._tool_active("qq_profile")),
            PokeQQUserTool(plugin=self, active=self._tool_active("poke", False)),
            SendQQProfileLikeTool(plugin=self, active=self._tool_active("qq_like", False)),
            PaymentQRTool(plugin=self, active=self._tool_active("payqr")),
            Anime1UpdatesTool(plugin=self, active=self._tool_active("anime1")),
            Anime1WatchURLTool(plugin=self, active=self._tool_active("anime1")),
            RandomVoiceTool(plugin=self, active=self._tool_active("voice")),
            SteamSearchTool(plugin=self, active=self._tool_active("steam")),
            WebBrowserTool(plugin=self, active=self._web_browser_tool_active()),
            FindXAccountTool(plugin=self, active=self._tool_active("twitter", False)),
            GetXPostTool(plugin=self, active=self._tool_active("twitter", False)),
            GetXRecentPostsTool(plugin=self, active=self._tool_active("twitter", False)),
            SearchXPostsTool(plugin=self, active=self._tool_active("twitter", False)),
            BotQQProfileTool(plugin=self, active=self._tool_active("bot_profile", False)),
            SearchCurrentGroupChatHistoryTool(
                plugin=self,
                active=self._tool_active("chat_history", False),
            ),
        ]

    def refresh_llm_tool_states(
        self,
        changed_modules: list[str] | tuple[str, ...] | set[str] | None = None,
    ) -> list[str]:
        """Apply saved module tool switches to this plugin's registered tools.

        AstrBot keeps the same ``FunctionTool`` instances after registration.
        Updating those instances is enough for the next Agent request, while
        leaving any tools registered by other plugins untouched.
        """

        module_by_tool = {
            QQ_AVATAR_TOOL_NAME: ("qq_avatar", True),
            QQ_GROUP_MEMBER_TOOL_NAME: ("qq_member", True),
            QQ_GROUP_MEMBER_LIST_TOOL_NAME: ("qq_member", True),
            QQ_GROUP_INFO_TOOL_NAME: ("qq_member", True),
            QQ_PROFILE_TOOL_NAME: ("qq_profile", True),
            POKE_TOOL_NAME: ("poke", False),
            QQ_LIKE_TOOL_NAME: ("qq_like", False),
            PAYQR_TOOL_NAME: ("payqr", True),
            "get_anime1_updates": ("anime1", True),
            "get_anime1_watch_url": ("anime1", True),
            VOICE_TOOL_NAME: ("voice", True),
            STEAM_TOOL_NAME: ("steam", True),
            WEB_BROWSER_TOOL_NAME: ("web_browser", False),
            X_ACCOUNT_TOOL_NAME: ("twitter", False),
            X_POST_TOOL_NAME: ("twitter", False),
            X_RECENT_POSTS_TOOL_NAME: ("twitter", False),
            X_SEARCH_TOOL_NAME: ("twitter", False),
            BOT_PROFILE_TOOL_NAME: ("bot_profile", False),
            CHAT_HISTORY_TOOL_NAME: ("chat_history", False),
        }
        affected_modules = (
            {clean_text(module) for module in changed_modules}
            if changed_modules is not None
            else None
        )
        updated: list[str] = []
        for tool in getattr(self, "_registered_llm_tools", []):
            name = clean_text(getattr(tool, "name", ""))
            mapping = module_by_tool.get(name)
            if mapping is None:
                continue
            module, default = mapping
            if affected_modules is not None and module not in affected_modules:
                continue
            active = (
                self._web_browser_tool_active()
                if module == "web_browser"
                else self._tool_active(module, default)
            )
            if bool(getattr(tool, "active", True)) != active:
                tool.active = active
                updated.append(name)
        if affected_modules is None or "general" in affected_modules:
            sync_names = getattr(self, "_sync_onebot_platform_names", None)
            if callable(sync_names):
                sync_names()
        if affected_modules is None or bool(
            affected_modules & {"general", "anti_revoke"}
        ):
            attach_anti_revoke = getattr(self, "_attach_anti_revoke_bots", None)
            if callable(attach_anti_revoke):
                attach_anti_revoke()
        return updated

    async def send_chat_history_card(
        self,
        event: AstrMessageEvent,
        result: ChatHistorySearchResult,
        *,
        requested: Any,
        skin: Any,
    ) -> tuple[bool, str]:
        """Optionally render and send a bounded history summary through AstrBot T2I."""

        settings = self.chat_history.settings()
        if not settings.card_enabled:
            return False, ""
        should_render = (
            settings.card_auto_render
            if requested is None
            else read_bool(requested, False)
        )
        if not should_render:
            return False, ""

        selected_skin = self.chat_history_card.normalize_skin(
            skin,
            default=settings.card_default_skin,
        )
        card_result = await self.chat_history_card.render(
            self,
            result,
            timezone=self.chat_history.timezone(),
            skin=selected_skin,
            include_sender_qq=settings.include_sender_qq,
            max_messages=settings.card_max_messages,
            max_chars=settings.card_max_chars,
        )
        if card_result.error:
            logger.warning(
                "[%s] chat history card was not rendered: %s",
                PLUGIN_ID,
                card_result.error,
            )
            return False, f"历史摘要卡片未发送：{card_result.error}"
        try:
            await event.send(
                event.chain_result([Comp.Image.fromURL(card_result.image_url)])
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("[%s] chat history card send failed: %r", PLUGIN_ID, exc)
            return False, "历史摘要卡片已生成，但发送失败。"
        return True, ""

    @filter.event_message_type(filter.EventMessageType.ALL, priority=100000)
    async def poke_synthetic_command_identity_guard(
        self,
        event: AstrMessageEvent,
    ) -> None:
        """Keep the original poker identity for downstream command parameters."""

        if not is_poke_synthetic_command(event):
            return
        materialize_poke_synthetic_command_sender(event)
        event.should_call_llm(True)

    @filter.event_message_type(filter.EventMessageType.ALL, priority=99999)
    async def chat_history_capture_handler(self, event: AstrMessageEvent) -> None:
        """Record only normalized text for explicitly enabled QQ group history search."""

        if (
            is_poke_synthetic_command(event)
            or not self.enabled()
            or not self.chat_history.enabled()
        ):
            return
        try:
            await self.chat_history.capture_event(event)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[%s] chat history capture failed: %r", PLUGIN_ID, exc)

    @filter.event_message_type(filter.EventMessageType.ALL, priority=99998)
    async def wake_enhance_handler(self, event: AstrMessageEvent):
        if is_poke_synthetic_command(event) or not self.enabled():
            return
        result = await self.wake.apply(event)
        if result == "prefix_llm":
            logger.info(
                "[%s] blocked wake-prefixed ordinary message from default LLM (session=%s)",
                PLUGIN_ID,
                clean_text(getattr(event, "unified_msg_origin", "")),
            )
            _record_dashboard_activity(
                self,
                "wake",
                "拦截唤醒词缀普通消息",
                detail="已阻止该消息继续进入默认 LLM，避免普通消息被误回复。",
                event=event,
            )
            return

        is_stopped = getattr(event, "is_stopped", None)
        if result and callable(is_stopped) and is_stopped():
            logger.info(
                "[%s] wake enhancement stopped a message (reason=%s, session=%s)",
                PLUGIN_ID,
                result,
                clean_text(getattr(event, "unified_msg_origin", "")),
            )
            _record_dashboard_activity(
                self,
                "wake",
                "唤醒增强已拦截消息",
                detail=f"拦截规则：{clean_text(result, 'unknown')}。",
                event=event,
            )

    @filter.on_llm_request(priority=-99999)
    async def official_platform_tools_handler(
        self, event: AstrMessageEvent, request: Any
    ) -> None:
        """Remove our unavailable tools from this request, never the global registry."""
        if not is_qq_official_event(event):
            return
        tool_set = getattr(request, "func_tool", None)
        if not isinstance(tool_set, ToolSet):
            return
        unsupported = {
            QQ_AVATAR_TOOL_NAME,
            QQ_GROUP_MEMBER_TOOL_NAME,
            QQ_GROUP_MEMBER_LIST_TOOL_NAME,
            QQ_GROUP_INFO_TOOL_NAME,
            QQ_PROFILE_TOOL_NAME,
            POKE_TOOL_NAME,
            QQ_LIKE_TOOL_NAME,
            BOT_PROFILE_TOOL_NAME,
        }
        own_tools = {
            id(tool)
            for tool in getattr(self, "_registered_llm_tools", [])
            if tool.name in unsupported
        }

        def unavailable(tool: Any) -> bool:
            # Recent AstrBot versions expose permission proxies in request ToolSets.
            # Follow only the wrapped object identity, never a name shared by others.
            seen: set[int] = set()
            while tool is not None and id(tool) not in seen:
                if id(tool) in own_tools:
                    return True
                seen.add(id(tool))
                tool = getattr(tool, "_wrapped", None)
            return False

        available = [tool for tool in tool_set.tools if not unavailable(tool)]
        if len(available) != len(tool_set.tools):
            request.func_tool = ToolSet(tools=available)

    @filter.on_llm_request(priority=99999)
    async def poke_synthetic_command_llm_context_handler(
        self,
        event: AstrMessageEvent,
        request: Any,
    ) -> None:
        """Tell an explicitly invoked Agent that this command is plugin-authored."""

        if not is_poke_synthetic_command(event) or _request_has_text_marker(
            request,
            _POKE_SYNTHETIC_CONTEXT_MARKER,
        ):
            return
        metadata = event.get_extra(POKE_SYNTHETIC_COMMAND_EXTRA, {})
        metadata = metadata if isinstance(metadata, dict) else {}
        source_user_id = clean_text(metadata.get("source_user_id"), "未知")
        context_text = (
            f"{_POKE_SYNTHETIC_CONTEXT_MARKER}\n"
            "当前输入中的命令由你先前的戳一戳互动模块自动发起，"
            "不是群成员发送的消息。"
            f"原始触发者 QQ 为 {source_user_id}，其动作只是戳了你一下。"
        )
        parts = getattr(request, "extra_user_content_parts", None)
        if isinstance(parts, list):
            parts.append(_mark_content_part_temporary(TextPart(text=context_text)))
            return
        original_prompt = clean_text(getattr(request, "prompt", ""))
        request.prompt = f"{original_prompt}\n\n{context_text}".strip()

    @filter.on_llm_request(priority=99996)
    async def poke_persona_llm_context_handler(
        self,
        event: AstrMessageEvent,
        request: Any,
    ) -> None:
        """Disambiguate the current poker from other users in shared history."""

        if not self.enabled():
            return
        context = poke_persona_context_for_event(event)
        marker = context.split("\n", 1)[0] if context else ""
        if not context or _request_has_text_marker(request, marker):
            return
        parts = getattr(request, "extra_user_content_parts", None)
        if isinstance(parts, list):
            parts.append(_mark_content_part_temporary(TextPart(text=context)))
            return
        original_prompt = clean_text(getattr(request, "prompt", ""))
        request.prompt = f"{original_prompt}\n\n{context}".strip()

    @filter.event_message_type(filter.EventMessageType.ALL, priority=99997)
    async def reply_media_guard_handler(self, event: AstrMessageEvent) -> None:
        """Resolve quoted message sources before AstrBot builds visual input."""

        if not self.enabled():
            return
        self.reply_media_guard.remember_self_authored_images(event)
        image_result = await self.reply_media_guard.mark_bot_reply_images(event)
        if not image_result.marked_image_count:
            return
        event._helper_tools_reply_media_marker = BOT_REPLY_IMAGE_MARKER
        logger.info(
            "[%s] labeled %d bot-authored quote(s) containing %d image(s)",
            PLUGIN_ID,
            image_result.marked_reply_count,
            image_result.marked_image_count,
        )
        _record_dashboard_activity(
            self,
            "reply_media_guard",
            "标注引用图片来源",
            detail=(
                f"已标注 {image_result.marked_reply_count} 条引用消息中的 "
                f"{image_result.marked_image_count} 张图片来源。"
            ),
            event=event,
        )

    @filter.on_llm_request(priority=99998)
    async def wake_llm_request_guard(self, event: AstrMessageEvent, _request: Any):
        """Last-resort guard for LLM fallbacks blocked by wake enhancement."""
        if not self.enabled() or not self.wake.is_llm_request_blocked(event):
            return
        reason = self.wake.llm_request_block_reason(event) or "unspecified"
        logger.warning(
            "[%s] blocked a late LLM request (reason=%s, session=%s)",
            PLUGIN_ID,
            reason,
            clean_text(getattr(event, "unified_msg_origin", "")),
        )
        event.stop_event()

    @filter.on_llm_request(priority=-99997)
    async def reply_media_llm_request_context_handler(
        self,
        event: AstrMessageEvent,
        request: Any,
        _final: bool = False,
    ) -> None:
        """Keep quoted self-authored image provenance even if adapter hydration was late."""

        if not self.enabled() or not self.reply_media_guard.enabled():
            return
        if WakeService.is_llm_request_blocked(event):
            return
        stopped = getattr(event, "is_stopped", None)
        if callable(stopped) and stopped():
            return
        marker = clean_text(getattr(event, "_helper_tools_reply_media_marker", ""))
        if not marker:
            image_result = await self.reply_media_guard.mark_bot_reply_images(event)
            if image_result.marked_image_count:
                marker = BOT_REPLY_IMAGE_MARKER
                event._helper_tools_reply_media_marker = marker
        pipeline = getattr(self, "reply_media_request_pipeline", None)
        # Leave image_urls intact until the provider and late request hooks have run.
        if not _final and pipeline is not None and pipeline.installed:
            if marker:
                _append_reply_media_marker(request, BOT_REPLY_IMAGE_MARKER)
            return
        annotated = await annotate_quoted_images(event, request)
        if marker or annotated:
            _append_reply_media_marker(request, BOT_REPLY_IMAGE_MARKER)
        if annotated:
            logger.info(
                "[%s] attached per-image quoted provenance (images=%d, session=%s)",
                PLUGIN_ID, annotated, clean_text(getattr(event, "unified_msg_origin", "")),
            )

    @filter.on_llm_request(priority=22)
    async def perception_context_handler(
        self,
        event: AstrMessageEvent,
        request: Any,
    ) -> None:
        """Attach trusted current-turn environment metadata without persisting it."""

        if (
            not self.enabled()
            or not self.perception.enabled()
            or request_has_perception_context(request)
        ):
            return
        is_stopped = getattr(event, "is_stopped", None)
        if callable(is_stopped) and is_stopped():
            return
        context = await self.perception.context_for_event(event)
        if not context:
            return
        parts = getattr(request, "extra_user_content_parts", None)
        if isinstance(parts, list):
            parts.append(_mark_content_part_temporary(TextPart(text=context)))
        else:
            original_prompt = clean_text(getattr(request, "prompt", ""))
            request.prompt = f"{original_prompt}\n\n{context}".strip()

        log_mode = self.perception.log_mode()
        if log_mode == PERCEPTION_LOG_OFF:
            return
        session = clean_text(getattr(event, "unified_msg_origin", ""))
        context_chars = len(context)
        if log_mode == PERCEPTION_LOG_FULL:
            logger.info(
                "[%s] attached temporary environment perception context "
                "(session=%s, chars=%d, content=%r)",
                PLUGIN_ID,
                session,
                context_chars,
                context,
            )
            return
        logger.info(
            "[%s] attached temporary environment perception context "
            "(session=%s, chars=%d)",
            PLUGIN_ID,
            session,
            context_chars,
        )

    @filter.on_llm_request(priority=20)
    async def chat_history_auto_recall_handler(
        self, event: AstrMessageEvent, request: Any
    ) -> None:
        """Retrieve explicit recaps only after normal wake and scope checks."""
        if (
            not self._tool_active("chat_history", False)
            or not read_bool(cfg(self.config, "chat_history", "auto_recall_enabled", True), True)
            or is_poke_synthetic_command(event)
            or WakeService.is_llm_request_blocked(event)
        ):
            return
        stopped = getattr(event, "is_stopped", None)
        if callable(stopped) and stopped():
            return
        parts = getattr(request, "extra_user_content_parts", None)
        # Never persist retrieved chat text by appending it to the user's prompt.
        if not isinstance(parts, list) or _request_has_text_marker(request, AUTO_RECALL_MARKER):
            return
        tool_set = getattr(request, "func_tool", None)
        if isinstance(tool_set, ToolSet) and not any(
            tool.name == CHAT_HISTORY_TOOL_NAME and getattr(tool, "active", True)
            for tool in tool_set.tools
        ):
            return
        if any(
            tool.name == CHAT_HISTORY_TOOL_NAME and not getattr(tool, "active", True)
            for tool in getattr(self, "_registered_llm_tools", [])
        ):
            return
        getter = getattr(event, "get_messages", None)
        messages = getter() if callable(getter) else None
        text = (
            " ".join(item.text for item in messages if isinstance(item, Comp.Plain))
            if isinstance(messages, list)
            else clean_text(getattr(event, "message_str", ""))
        )
        if not text:
            return
        cached = getattr(event, "_helper_tools_chat_history_recall", None)
        if isinstance(cached, tuple) and cached[0] == text:
            context = cached[1]
        else:
            timestamp = _int_arg(getattr(getattr(event, "message_obj", None), "timestamp", None))
            now = datetime.now(self.chat_history.timezone())
            if timestamp is not None and timestamp > 0:
                try:
                    now = datetime.fromtimestamp(timestamp, self.chat_history.timezone())
                except (ValueError, OverflowError, OSError):
                    pass
            try:
                context = await prepare_auto_recall(self.chat_history, event, text, now=now)
            except Exception as exc:  # noqa: BLE001
                logger.warning("[%s] auto history recall failed (%s)", PLUGIN_ID, type(exc).__name__)
                context = f"{AUTO_RECALL_MARKER}\n本次历史读取失败，没有返回可供总结的记录。请如实说明，不能编造。"
            event._helper_tools_chat_history_recall = (text, context)
        if not context:
            return
        # Other hooks may stop the event while a protocol request is pending.
        if WakeService.is_llm_request_blocked(event) or (callable(stopped) and stopped()):
            return
        parts.append(_mark_content_part_temporary(TextPart(text=context)))
        prompt = getattr(request, "system_prompt", None)
        if isinstance(prompt, str) and AUTO_RECALL_INSTRUCTION not in prompt:
            request.system_prompt = f"{prompt}\n\n{AUTO_RECALL_INSTRUCTION}".strip()
        logger.info("[%s] attached automatic current-group recap (chars=%d)", PLUGIN_ID, len(context))

    @filter.on_llm_request(priority=18)
    async def twitter_context_handler(
        self,
        event: AstrMessageEvent,
        request: Any,
    ) -> None:
        """Attach a referenced X post as temporary, untrusted evidence for this turn only."""
        if (
            not self.enabled()
            or not _module_enabled(self.config, "twitter", False)
            or self.twitter.auto_parse_mode() == "off"
            or request_has_twitter_context(request)
        ):
            return
        is_stopped = getattr(event, "is_stopped", None)
        if callable(is_stopped) and is_stopped():
            return

        context_result = getattr(event, "_helper_tools_twitter_context_result", None)
        if not isinstance(context_result, TwitterContext):
            context_result = await self.twitter.context_for_event_result(
                event,
                include_images=self.twitter.auto_parse_attach_images(),
            )
            if not context_result.text:
                return
            event._helper_tools_twitter_context_result = context_result

        parts = getattr(request, "extra_user_content_parts", None)
        if isinstance(parts, list):
            parts.append(_mark_content_part_temporary(TextPart(text=context_result.text)))
            for index, image in enumerate(context_result.images, start=1):
                if not image.data_url:
                    continue
                parts.append(
                    _mark_content_part_temporary(
                        ImageURLPart(
                            image_url=ImageURLPart.ImageURL(
                                url=image.data_url,
                                id=f"twitter-image-{index}",
                            )
                        )
                    )
                )
        else:
            original_prompt = clean_text(getattr(request, "prompt", ""))
            fallback_text = context_result.text
            if context_result.images:
                fallback_text += (
                    "\n\n通过过滤的 X/Twitter 图片已读取，但当前请求不支持附加图片，"
                    "本轮不会使用图片内容。"
                )
            request.prompt = f"{original_prompt}\n\n{fallback_text}".strip()
        logger.info(
            "[%s] attached X/Twitter context (session=%s, images=%d)",
            PLUGIN_ID,
            clean_text(getattr(event, "unified_msg_origin", "")),
            len(context_result.images),
        )
        twitter_failed = "[X/Twitter 解析失败]" in context_result.text
        _record_dashboard_activity(
            self,
            "twitter",
            "注入 X/Twitter 上下文",
            status="warning" if twitter_failed else "success",
            detail=(
                "推文读取未完整成功，已向模型说明可用边界。"
                if twitter_failed
                else f"已附带公开资料和 {len(context_result.images)} 张通过安全过滤的图片。"
            ),
            event=event,
        )

    @filter.on_llm_request(priority=19)
    async def qq_like_persona_context_handler(
        self,
        event: AstrMessageEvent,
        request: Any,
    ) -> None:
        """Give one QQ-like result to the current persona without saving it."""
        if not self.enabled() or not _module_enabled(self.config, "qq_like", False):
            return
        context = self.qq_like.take_persona_context(event)
        if not context:
            return
        parts = getattr(request, "extra_user_content_parts", None)
        if not isinstance(parts, list):
            logger.warning(
                "[%s] QQ like persona context was skipped because this request has no temporary content parts",
                PLUGIN_ID,
            )
            return
        parts.append(_mark_content_part_temporary(TextPart(text=context)))
        logger.info(
            "[%s] attached temporary QQ like result for persona reply (session=%s)",
            PLUGIN_ID,
            clean_text(getattr(event, "unified_msg_origin", "")),
        )

    @filter.on_agent_done(priority=20)
    async def temporary_agent_history_guard(
        self,
        event: AstrMessageEvent,
        run_context: ContextWrapper[AstrAgentContext],
        _response: Any,
    ) -> None:
        poke_messages = mark_poke_agent_messages_temporary(
            event,
            run_context,
        )
        if poke_messages:
            logger.info(
                "[%s] excluded %d poke-triggered Agent message(s) from future history",
                PLUGIN_ID,
                poke_messages,
            )
        marked_messages = _mark_temporary_tool_results(run_context)
        if marked_messages:
            logger.info(
                "[%s] excluded %d temporary context message(s) from future history",
                PLUGIN_ID,
                marked_messages,
            )

    @filter.on_decorating_result(priority=20)
    async def wake_after_result(self, event: AstrMessageEvent):
        if not self.enabled():
            return
        await self.wake.on_decorating_result(event)

    @filter.event_message_type(filter.EventMessageType.ALL, priority=-99998)
    async def reply_media_context_handler(self, event: AstrMessageEvent):
        """Prepare references owned by Helper Tools (excluding media cards)."""

        if not self.enabled():
            return
        twitter_reference = self.twitter.prepare_event(event)
        is_stopped = getattr(event, "is_stopped", None)
        stopped = callable(is_stopped) and is_stopped()
        if (
            twitter_reference is not None
            and _module_enabled(self.config, "twitter", False)
            and self.twitter.auto_parse_mode() == "direct"
            and not stopped
            and not self.wake.is_llm_request_blocked(event)
        ):
            event.should_call_llm(True)


    @filter.event_message_type(filter.EventMessageType.ALL, priority=-99999)
    async def empty_wake_prompt_handler(self, event: AstrMessageEvent):
        """Give explicit no-text wakes a temporary LLM-readable prompt."""

        if not self.enabled() or not self.wake.inject_empty_wake_prompt(event):
            return
        logger.info(
            "[%s] attached temporary prompt for an empty explicit wake (session=%s)",
            PLUGIN_ID,
            clean_text(getattr(event, "unified_msg_origin", "")),
        )

    @addressed_command("helper_x_search", alias={"助手X搜索"})
    async def twitter_search_command(
        self,
        event: AstrMessageEvent,
        query: str = "",
        query_2: str = "",
        query_3: str = "",
        query_4: str = "",
        query_5: str = "",
        query_6: str = "",
    ):
        """Search public X posts without colliding with generic social-media commands."""

        event.stop_event()
        if not self._twitter_commands_enabled():
            yield event.plain_result("X/Twitter 查询命令当前未启用。")
            return
        try:
            result = await self.twitter.search_posts(
                _join_command_terms(query, query_2, query_3, query_4, query_5, query_6)
            )
            yield event.chain_result(await self.twitter.build_command_chain(result))
        except TwitterError as exc:
            yield event.plain_result(exc.user_message)
        except Exception as exc:  # noqa: BLE001 - command failures must not enter LLM flow
            logger.warning("[%s] X search command failed: %r", PLUGIN_ID, exc)
            yield event.plain_result("X/Twitter 搜索发生意外错误，未返回结果。")

    @addressed_command("helper_x_account", alias={"助手X账号"})
    async def twitter_account_command(
        self,
        event: AstrMessageEvent,
        query: str = "",
        query_2: str = "",
        query_3: str = "",
        query_4: str = "",
        query_5: str = "",
        query_6: str = "",
    ):
        """Find an account by handle or public name."""

        event.stop_event()
        if not self._twitter_commands_enabled():
            yield event.plain_result("X/Twitter 查询命令当前未启用。")
            return
        try:
            result = await self.twitter.find_accounts(
                _join_command_terms(query, query_2, query_3, query_4, query_5, query_6)
            )
            yield event.chain_result(
                await self.twitter.build_command_chain(result, include_images=False)
            )
        except TwitterError as exc:
            yield event.plain_result(exc.user_message)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[%s] X account command failed: %r", PLUGIN_ID, exc)
            yield event.plain_result("X/Twitter 账号查询发生意外错误，未返回结果。")

    @addressed_command("helper_x_recent", alias={"助手X近况"})
    async def twitter_recent_command(
        self,
        event: AstrMessageEvent,
        account: str,
        limit: int = 8,
    ):
        """Read recent public posts from a known X account."""

        event.stop_event()
        if not self._twitter_commands_enabled():
            yield event.plain_result("X/Twitter 查询命令当前未启用。")
            return
        try:
            result = await self.twitter.get_recent_posts(clean_text(account), limit=limit)
            yield event.chain_result(await self.twitter.build_command_chain(result))
        except TwitterError as exc:
            yield event.plain_result(exc.user_message)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[%s] X recent-post command failed: %r", PLUGIN_ID, exc)
            yield event.plain_result("X/Twitter 最近动态读取发生意外错误，未返回结果。")

    @addressed_command("helper_x_post", alias={"助手X推文"})
    async def twitter_post_command(self, event: AstrMessageEvent, post: str):
        """Read a public post by its X/Twitter or configured Nitter URL."""

        event.stop_event()
        if not self._twitter_commands_enabled():
            yield event.plain_result("X/Twitter 查询命令当前未启用。")
            return
        try:
            result = await self.twitter.get_post(clean_text(post))
            yield event.chain_result(await self.twitter.build_command_chain(result))
        except TwitterError as exc:
            yield event.plain_result(exc.user_message)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[%s] X post command failed: %r", PLUGIN_ID, exc)
            yield event.plain_result("X/Twitter 推文读取发生意外错误，未返回结果。")

    @addressed_command("qq_avatar", alias={"qq头像", "头像"})
    async def qq_avatar_command(
        self,
        event: AstrMessageEvent,
        qq_id: str | None = None,
        size: str | None = None,
    ):
        if not self.enabled() or not _module_commands_enabled(self.config, "qq_avatar"):
            yield event.plain_result("QQ 头像命令当前未启用。")
            event.stop_event()
            return
        requested_qq_id = clean_text(qq_id)
        requested_size = clean_text(size)
        if requested_qq_id in ALLOWED_AVATAR_SIZES and not requested_size:
            requested_size = requested_qq_id
            requested_qq_id = ""
        resolved_qq_id, error = self.qq.resolve_qq_id(event, requested_qq_id)
        if error:
            yield event.plain_result(error)
            event.stop_event()
            return
        assert resolved_qq_id is not None
        avatar_size = normalize_avatar_size(requested_size, self.qq.avatar_default_size())
        yield event.chain_result(self.qq.command_avatar_chain(resolved_qq_id, avatar_size))
        event.stop_event()

    @filter.permission_type(filter.PermissionType.ADMIN)
    @addressed_command("random_avatar", alias={"随机头像", "换随机头像", "换头像"})
    async def random_avatar_command(self, event: AstrMessageEvent):
        if not self.enabled() or not _module_commands_enabled(self.config, "qq_avatar"):
            yield event.plain_result("QQ 头像命令当前未启用。")
            event.stop_event()
            return
        if not self.avatar_rotation.manual_command_enabled():
            yield event.plain_result("QQ 头像随机更换手动命令当前未启用。")
            event.stop_event()
            return
        yield event.plain_result(
            await _guarded_text(
                "随机更换 Bot 头像",
                self.avatar_rotation.change_once(event, reason="manual"),
            )
        )
        event.stop_event()

    @addressed_command("戳", alias={"戳我", "戳全体成员"})
    async def poke_command(self, event: AstrMessageEvent):
        if (
            not self.enabled()
            or not self.poke.enabled()
            or not self.poke.commands_enabled()
        ):
            return
        result = await self.poke.handle_command(event)
        yield event.plain_result(result)
        event.should_call_llm(True)
        event.stop_event()

    @filter.permission_type(filter.PermissionType.ADMIN)
    @addressed_command("戳命令列表", alias={"导出戳命令", "随机命令列表"})
    async def poke_command_list_command(self, event: AstrMessageEvent):
        """Export the normalized command pool, one command per line."""

        if (
            not self.enabled()
            or not self.poke.enabled()
            or not self.poke.commands_enabled()
        ):
            return
        commands = self.poke.export_command_pool()
        yield event.plain_result(
            "\n".join(commands) if commands else "当前没有配置可随机调用的命令。"
        )
        event.stop_event()

    @filter.permission_type(filter.PermissionType.ADMIN)
    @addressed_command("撤回转发", alias={"设置撤回转发"})
    async def anti_revoke_add_target(
        self,
        event: AstrMessageEvent,
        group_id: str | None = None,
        target: str | None = None,
    ):
        if (
            not self.enabled()
            or not self.anti_revoke.enabled()
            or not self.anti_revoke.commands_enabled()
        ):
            return
        if not clean_text(group_id):
            getter = getattr(event, "get_group_id", None)
            group_id = clean_text(getter() if callable(getter) else "")
        if not clean_text(group_id):
            yield event.plain_result("请提供群号，格式：撤回转发 群号 @QQ号 或 #群号。")
        else:
            yield event.plain_result(
                self.anti_revoke.add_forward_target(group_id, clean_text(target))
            )
        event.stop_event()

    @filter.permission_type(filter.PermissionType.ADMIN)
    @addressed_command("取消撤回转发")
    async def anti_revoke_remove_target(
        self,
        event: AstrMessageEvent,
        group_id: str | None = None,
        target: str | None = None,
    ):
        if (
            not self.enabled()
            or not self.anti_revoke.enabled()
            or not self.anti_revoke.commands_enabled()
        ):
            return
        if not clean_text(group_id):
            getter = getattr(event, "get_group_id", None)
            group_id = clean_text(getter() if callable(getter) else "")
        if not clean_text(group_id):
            yield event.plain_result("请提供群号，格式：取消撤回转发 群号 [@QQ号 或 #群号]。")
        else:
            yield event.plain_result(
                self.anti_revoke.remove_forward_target(group_id, clean_text(target))
            )
        event.stop_event()

    @filter.permission_type(filter.PermissionType.ADMIN)
    @addressed_command("查看撤回转发")
    async def anti_revoke_list_targets(self, event: AstrMessageEvent):
        if (
            not self.enabled()
            or not self.anti_revoke.enabled()
            or not self.anti_revoke.commands_enabled()
        ):
            return
        yield event.plain_result(self.anti_revoke.list_forward_targets())
        event.stop_event()

    @addressed_command("qq_member", alias={"群成员信息", "qq成员"})
    async def qq_member_command(
        self,
        event: AstrMessageEvent,
        qq_id: str | None = None,
        group_id: str | None = None,
    ):
        if not self.enabled() or not _module_commands_enabled(self.config, "qq_member"):
            yield event.plain_result("QQ群成员信息命令当前未启用。")
            event.stop_event()
            return
        result = await _guarded_text(
            "查询群成员信息",
            self.qq.get_group_member_result(
                event=event,
                qq_id=clean_text(qq_id),
                group_id=clean_text(group_id),
            ),
        )
        yield event.plain_result(result)
        event.stop_event()

    @addressed_command("qq_profile", alias={"qq资料", "box", "盒", "开盒"})
    async def qq_profile_command(
        self,
        event: AstrMessageEvent,
        qq_id: str | None = None,
        group_id: str | None = None,
    ):
        if not self.enabled() or not _module_commands_enabled(self.config, "qq_profile"):
            yield event.plain_result("QQ 资料命令当前未启用。")
            event.stop_event()
            return
        resolved_qq_id, error = self.qq.resolve_qq_id(event, clean_text(qq_id))
        if error:
            yield event.plain_result(error)
            event.stop_event()
            return
        assert resolved_qq_id is not None
        try:
            result = await self.qq.get_profile_result(
                event=event,
                qq_id=resolved_qq_id,
                group_id=clean_text(group_id),
                include_avatar=False,
                return_image=False,
            )
        except Exception as exc:  # noqa: BLE001 - 各协议端异常类型不统一
            logger.warning("[%s] 查询 QQ 资料失败: %r", PLUGIN_ID, exc)
            yield event.plain_result(_friendly_onebot_error("查询 QQ 资料", exc))
            event.stop_event()
            return
        if not isinstance(result, str):
            yield event.plain_result("QQ 资料结果格式异常。")
            event.stop_event()
            return
        chain: list[Any] = []
        if read_bool(cfg(self.config, "qq_profile", "send_avatar_in_command", True), True):
            chain.append(Comp.Image.fromURL(build_qq_avatar_url(resolved_qq_id, self.qq.avatar_default_size())))
        chain.append(Comp.Plain(result))
        yield event.chain_result(chain)
        event.stop_event()


    @addressed_command("payqr", alias={"收款码", "打钱"})
    async def payqr_command(self, event: AstrMessageEvent):
        if not self.enabled() or not _module_commands_enabled(self.config, "payqr"):
            yield event.plain_result("收款码命令当前未启用。")
            event.stop_event()
            return
        chain, error = self.payqr.build_chain()
        if error:
            yield event.plain_result(error)
            event.stop_event()
            return
        assert chain is not None
        yield event.chain_result(chain)
        event.stop_event()

    @addressed_command("anime1_update", alias={"anime_update", "更新anime1"})
    async def anime1_update_command(self, event: AstrMessageEvent):
        if not self.enabled() or not _module_commands_enabled(self.config, "anime1"):
            yield event.plain_result("Anime1 命令当前未启用。")
            event.stop_event()
            return
        try:
            count = await self.anime1.update_cache()
        except Exception as exc:  # noqa: BLE001 - surface upstream fetch failures
            yield event.plain_result(f"Anime1 更新失败: {exc}")
            event.stop_event()
            return
        yield event.plain_result(f"Anime1 缓存已更新，共 {count} 条。")
        event.stop_event()

    @addressed_command("anime1", alias={"番剧更新"})
    async def anime1_command(
        self,
        event: AstrMessageEvent,
        arg1: str | None = None,
        arg2: str | None = None,
        arg3: str | None = None,
    ):
        if not self.enabled() or not _module_commands_enabled(self.config, "anime1"):
            yield event.plain_result("Anime1 命令当前未启用。")
            event.stop_event()
            return
        query, time_range, limit = self._parse_anime_args(arg1, arg2, arg3)
        result = await self.anime1.get_updates(
            use_cache=True,
            query=query,
            time_range=time_range,
            limit=limit,
        )
        yield event.plain_result(result)
        event.stop_event()

    @addressed_command("anime1_url", alias={"番剧链接"})
    async def anime1_url_command(self, event: AstrMessageEvent, anime_id: str | None = None):
        if not self.enabled() or not _module_commands_enabled(self.config, "anime1"):
            yield event.plain_result("Anime1 命令当前未启用。")
            event.stop_event()
            return
        yield event.plain_result(await self.anime1.get_watch_url(anime_id))
        event.stop_event()

    @filter.permission_type(filter.PermissionType.ADMIN)
    @addressed_command("设置头像")
    async def set_bot_avatar_command(self, event: AstrMessageEvent, image_url: str | None = None):
        if not self.enabled() or not _module_commands_enabled(self.config, "bot_profile"):
            yield event.plain_result("Bot QQ 资料命令当前未启用。")
            event.stop_event()
            return
        yield event.plain_result(
            await _guarded_text(
                "设置 Bot 头像",
                self.bot_profile.set_avatar(event, clean_text(image_url)),
            )
        )
        event.stop_event()

    @filter.permission_type(filter.PermissionType.ADMIN)
    @addressed_command("设置昵称")
    async def set_bot_nickname_command(self, event: AstrMessageEvent, nickname: str | None = None):
        if not self.enabled() or not _module_commands_enabled(self.config, "bot_profile"):
            yield event.plain_result("Bot QQ 资料命令当前未启用。")
            event.stop_event()
            return
        yield event.plain_result(
            await _guarded_text(
                "设置 Bot 昵称",
                self.bot_profile.set_nickname(event, clean_text(nickname)),
            )
        )
        event.stop_event()

    @filter.permission_type(filter.PermissionType.ADMIN)
    @addressed_command("设置签名")
    async def set_bot_signature_command(self, event: AstrMessageEvent, signature: str | None = None):
        if not self.enabled() or not _module_commands_enabled(self.config, "bot_profile"):
            yield event.plain_result("Bot QQ 资料命令当前未启用。")
            event.stop_event()
            return
        yield event.plain_result(
            await _guarded_text(
                "设置 Bot 签名",
                self.bot_profile.set_signature(event, clean_text(signature)),
            )
        )
        event.stop_event()

    @filter.permission_type(filter.PermissionType.ADMIN)
    @addressed_command("设置状态")
    async def set_bot_status_command(self, event: AstrMessageEvent, status_name: str | None = None):
        if not self.enabled() or not _module_commands_enabled(self.config, "bot_profile"):
            yield event.plain_result("Bot QQ 资料命令当前未启用。")
            event.stop_event()
            return
        yield event.plain_result(
            await _guarded_text(
                "设置 Bot 在线状态",
                self.bot_profile.set_status(event, clean_text(status_name)),
            )
        )
        event.stop_event()

    @filter.permission_type(filter.PermissionType.ADMIN)
    @addressed_command("切换人格")
    async def switch_persona_command(self, event: AstrMessageEvent, persona_id: str | None = None):
        if not self.enabled() or not _module_commands_enabled(self.config, "bot_profile"):
            yield event.plain_result("Bot QQ 资料命令当前未启用。")
            event.stop_event()
            return
        yield event.plain_result(
            await _guarded_text(
                "切换人格",
                self.bot_profile.switch_persona(event, clean_text(persona_id)),
            )
        )
        event.stop_event()

    @filter.permission_type(filter.PermissionType.ADMIN)
    @addressed_command("同步人格")
    async def sync_persona_command(self, event: AstrMessageEvent, persona_id: str | None = None):
        if not self.enabled() or not _module_commands_enabled(self.config, "bot_profile"):
            yield event.plain_result("Bot QQ 资料命令当前未启用。")
            event.stop_event()
            return
        yield event.plain_result(
            await _guarded_text(
                "同步人格资料",
                self.bot_profile.sync_with_persona(event, clean_text(persona_id)),
            )
        )
        event.stop_event()

    @filter.permission_type(filter.PermissionType.ADMIN)
    @addressed_command("人格列表", alias={"查看人格列表"})
    async def list_persona_command(self, event: AstrMessageEvent):
        if not self.enabled() or not _module_commands_enabled(self.config, "bot_profile"):
            yield event.plain_result("Bot QQ 资料命令当前未启用。")
            event.stop_event()
            return
        yield event.plain_result(self.bot_profile.list_personas())
        event.stop_event()

    @filter.event_message_type(filter.EventMessageType.ALL, priority=25)
    async def poke_interaction_handler(self, event: AstrMessageEvent):
        if not self.enabled():
            return
        try:
            response = await self.poke.handle_event(event)
        except Exception as exc:  # noqa: BLE001 - OneBot notice payloads vary by client
            logger.warning("[%s] poke interaction failed: %r", PLUGIN_ID, exc)
            return
        if not response.handled:
            return

        _record_dashboard_activity(
            self,
            "poke",
            "处理戳一戳互动",
            status="warning" if response.action in {"command_failed", "none", "cooldown"} else "success",
            detail=f"已选择互动动作：{clean_text(response.action, 'unknown')}。",
            event=event,
        )

        event.should_call_llm(True)
        if response.llm_prompt:
            mark_poke_persona_reply(event)
            conversation = await self.poke.conversation_for_event(event)
            yield event.request_llm(
                prompt=response.llm_prompt,
                conversation=conversation,
            )
            return
        if response.chain:
            yield event.chain_result(list(response.chain))

    @filter.event_message_type(filter.EventMessageType.ALL)
    async def dynamic_message_handler(self, event: AstrMessageEvent):
        if not self.enabled():
            return
        like_match = self.qq_like.match_message(
            event, core_wake_prefixes(self.context, [], event=event)
        )
        wake_triggered = self._message_has_command_address(event)
        text = (
            self._addressed_command_body(event) if wake_triggered
            else clean_text(getattr(event, "message_str", ""))
        )
        if not text and like_match is None:
            return

        like_result = (
            await self.qq_like.handle_message(
                event, like_match.text, use_persona_reply=like_match.use_persona_reply
            )
            if like_match is not None else None
        )
        if like_result is not None and like_result.handled:
            _record_dashboard_activity(
                self,
                "qq_like",
                "处理 QQ 名片点赞请求",
                detail="已处理一次 QQ 名片点赞互动。",
                event=event,
            )
            stopped = getattr(event, "is_stopped", None)
            can_use_persona_reply = (
                like_match is not None and like_match.use_persona_reply
                and bool(like_result.persona_context)
                and not (callable(stopped) and stopped())
                and not bool(getattr(event, "call_llm", False))
                and not self.wake.is_llm_request_blocked(event)
                and self.qq_like.attach_persona_context(
                    event,
                    like_result.persona_context,
                )
            )
            if can_use_persona_reply:
                # Wake the matched like interaction in AstrBot's default
                # pipeline so the active persona produces the only reply.
                event.is_at_or_wake_command = True
                return
            if like_result.reply:
                yield event.plain_result(like_result.reply)
            event.should_call_llm(True)
            if self.qq_like.stop_after_response():
                event.stop_event()
            return

        wallpaper_result = (
            await self.wallpaper.handle_message(event, text) if wake_triggered else None
        )
        if wallpaper_result is not None and wallpaper_result.handled:
            _record_dashboard_activity(
                self,
                "wallpaper",
                "处理壁纸图库命令",
                detail="已处理一次壁纸发送、存图或删图操作。",
                event=event,
            )
            if wallpaper_result.message:
                yield event.plain_result(wallpaper_result.message)
            if self.wallpaper.stop_after_response():
                event.stop_event()
            return

        steam_match = self.steam.match_message(
            text, wake_triggered=wake_triggered, allow_commands=wake_triggered
        )
        if steam_match.handled:
            try:
                chain, error = await self.steam.build_chain_for_message(steam_match.query)
            except Exception as exc:  # noqa: BLE001 - convert service errors to a reply
                _record_dashboard_activity(
                    self,
                    "steam",
                    "Steam 查询失败",
                    status="error",
                    detail=f"查询过程出现 {type(exc).__name__}。",
                    event=event,
                )
                yield event.plain_result(f"Steam 查询失败: {exc}")
                if steam_match.stop_event:
                    event.stop_event()
                return
            if error:
                _record_dashboard_activity(
                    self,
                    "steam",
                    "Steam 查询未返回结果",
                    status="warning",
                    detail="查询已处理，但没有得到可发送的结果。",
                    event=event,
                )
                yield event.plain_result(error)
                if steam_match.stop_event:
                    event.stop_event()
                return
            assert chain is not None
            _record_dashboard_activity(
                self,
                "steam",
                "完成 Steam 查询",
                detail="已生成 Steam 游戏资料回复。",
                event=event,
            )
            yield event.chain_result(chain)
            if steam_match.stop_event:
                event.stop_event()
            return

        if self.voice.should_handle_message(
            text, wake_triggered=wake_triggered, allow_commands=wake_triggered
        ):
            try:
                chain = await self.voice.build_chain()
            except Exception as exc:  # noqa: BLE001 - convert service errors to a reply
                _record_dashboard_activity(
                    self,
                    "voice",
                    "随机语音发送失败",
                    status="error",
                    detail=f"生成语音消息时出现 {type(exc).__name__}。",
                    event=event,
                )
                yield event.plain_result(f"随机语音发送失败: {exc}")
                if self.voice.stop_after_response():
                    event.stop_event()
                return
            _record_dashboard_activity(
                self,
                "voice",
                "发送随机语音",
                detail="已生成一条随机语音消息。",
                event=event,
            )
            yield event.chain_result(chain)
            if self.voice.stop_after_response():
                event.stop_event()

    @filter.on_plugin_error(priority=99999)
    async def poke_synthetic_command_plugin_error_logger(
        self,
        event: AstrMessageEvent,
        plugin_name: str,
        handler_name: str,
        error: Exception,
        _traceback_text: str,
    ) -> None:
        """Log exceptions raised while a poke-selected command is dispatched."""

        if not is_poke_synthetic_command(event):
            return
        extra = getattr(event, "get_extra", lambda *_args, **_kwargs: {})(
            POKE_SYNTHETIC_COMMAND_EXTRA,
            {},
        )
        command = clean_text(extra.get("command") if isinstance(extra, dict) else "")
        target_plugin = clean_text(plugin_name, "unknown_plugin")
        target_handler = clean_text(handler_name, "unknown_handler")
        session = clean_text(getattr(event, "unified_msg_origin", ""))
        logger.error(
            "[%s] poke command_reply failed command=%r plugin=%s handler=%s "
            "reason=plugin_exception error=%r session=%s",
            PLUGIN_ID,
            command,
            target_plugin,
            target_handler,
            error,
            session,
        )

    def _parse_anime_args(self, *args: str | None) -> tuple[str, str, int | None]:
        query_parts: list[str] = []
        time_range = ""
        limit: int | None = None
        range_tokens = {"年", "月", "周", "日", "天", "day", "week", "month", "year", "today", "全部", "all"}
        for raw in args:
            item = clean_text(raw)
            if not item:
                continue
            lowered = item.lower()
            if not time_range and (item in range_tokens or lowered in range_tokens):
                time_range = item
                continue
            if limit is None:
                try:
                    limit = int(item)
                    continue
                except ValueError:
                    pass
            query_parts.append(item)
        return " ".join(query_parts), time_range, limit
