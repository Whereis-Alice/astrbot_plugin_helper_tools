from __future__ import annotations

import asyncio
import random
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import astrbot.api.message_components as Comp
from astrbot.api import logger

from .helper_utils import (
    cfg,
    clean_text,
    core_wake_prefixes,
    expand_wake_prefixed_commands,
    fetch_bytes,
    parse_dynamic_command,
    read_bool,
    read_int,
    read_list,
)

VOICE_TOOL_NAME = "send_random_voice"


class VoiceService:
    def __init__(self, config: Any, data_dir: Path, context: Any | None = None) -> None:
        self.config = config
        self.context = context
        self.data_dir = data_dir
        self.cache_dir = data_dir / "voice_cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        try:
            self.library_dir().mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            logger.warning("[HelperTools] create voice library directory failed: %s", exc)

    def enabled(self) -> bool:
        return read_bool(cfg(self.config, "voice", "enabled", True), True)

    def tool_enabled(self) -> bool:
        return read_bool(cfg(self.config, "voice", "llm_tool_enabled", True), True)

    def commands_enabled(self) -> bool:
        return read_bool(cfg(self.config, "voice", "commands_enabled", True), True)

    def api_url(self) -> str:
        # Kept as an optional compatibility source for users with their own API.
        url = clean_text(cfg(self.config, "voice", "api_url", ""))
        # Older installations may have persisted the previous default. That
        # endpoint currently returns 404, so don't silently keep calling it.
        try:
            parsed = urlsplit(url)
            if (
                (parsed.hostname or "").casefold() == "api.ocoa.cn"
                and parsed.path.rstrip("/").casefold() == "/api/hjm.php"
            ):
                return ""
        except ValueError:
            return ""
        return url

    def library_dir(self) -> Path:
        configured = clean_text(cfg(self.config, "voice", "library_dir", ""))
        if configured:
            return Path(configured).expanduser()
        return self.data_dir / "voice_library"

    def timeout(self) -> int:
        return read_int(cfg(self.config, "voice", "timeout_seconds", 15), 15, minimum=3, maximum=120)

    def max_bytes(self) -> int:
        return read_int(cfg(self.config, "voice", "max_download_bytes", 8 * 1024 * 1024), 8 * 1024 * 1024, minimum=64 * 1024, maximum=50 * 1024 * 1024)

    def command_prefixes(self) -> list[str]:
        return read_list(cfg(self.config, "voice", "command_prefixes", ["voice_meme", "随机语音"]), ["voice_meme"])

    def command_aliases(self, *, include_plain: bool = False) -> list[str]:
        return expand_wake_prefixed_commands(
            self.command_prefixes(),
            core_wake_prefixes(self.context),
            include_plain=include_plain,
        )

    def trigger_keywords(self) -> list[str]:
        # 自动触发关键词的 fallback 必须是空列表：read_list 会把空列表回落到默认值，
        # 这里写内置关键词的话，用户在 WebUI 里清空也清不掉。
        return read_list(cfg(self.config, "voice", "trigger_keywords", []), [])

    def auto_trigger_enabled(self) -> bool:
        return read_bool(cfg(self.config, "voice", "auto_trigger_enabled", True), True)

    def stop_after_response(self) -> bool:
        return read_bool(cfg(self.config, "voice", "stop_event_after_response", True), True)

    def cache_max_files(self) -> int:
        return read_int(cfg(self.config, "voice", "cache_max_files", 30), 30, minimum=1, maximum=500)

    def should_handle_message(
        self, text: str, *, wake_triggered: bool = False, allow_commands: bool = True
    ) -> bool:
        if not self.enabled():
            return False
        if allow_commands and self.commands_enabled() and parse_dynamic_command(text, self.command_aliases(include_plain=wake_triggered)):
            return True
        if not self.auto_trigger_enabled():
            return False
        return any(keyword and keyword in text for keyword in self.trigger_keywords())

    async def download_voice(self) -> Path:
        # Directory enumeration and file reads can block on network-mounted or
        # slow disks; keep them off AstrBot's event loop.
        local_files = await asyncio.to_thread(self.local_voice_files)
        if local_files:
            return random.choice(local_files)

        url = self.api_url()
        if not url:
            raise FileNotFoundError(
                f"本地语音库为空：请将音频文件放入 {self.library_dir()}，或配置自有语音 API。"
            )
        data, content_type = await fetch_bytes(
            url,
            timeout_seconds=self.timeout(),
            max_bytes=self.max_bytes(),
        )
        suffix = self._audio_suffix(data, content_type)
        return await asyncio.to_thread(self._cache_voice, data, suffix)

    def _cache_voice(self, data: bytes, suffix: str) -> Path:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        path = self.cache_dir / f"voice_{int(time.time())}_{uuid.uuid4().hex[:8]}{suffix}"
        path.write_bytes(data)
        self.cleanup_cache()
        return path

    def local_voice_files(self) -> list[Path]:
        """Return usable user supplied clips from the local voice library."""

        directory = self.library_dir()
        try:
            directory.mkdir(parents=True, exist_ok=True)
            entries = list(directory.iterdir())
        except OSError:
            return []
        supported = {".mp3", ".wav", ".ogg", ".silk", ".amr", ".flac"}
        files: list[Path] = []
        for path in entries:
            if not path.is_file() or path.suffix.lower() not in supported:
                continue
            try:
                if path.stat().st_size <= 0:
                    continue
                with path.open("rb") as audio_file:
                    prefix = audio_file.read(64)
                if path.suffix.casefold() != self._audio_suffix(prefix, ""):
                    continue
            except (OSError, ValueError):
                continue
            files.append(path)
        return files

    @staticmethod
    def _audio_suffix(data: bytes, content_type: str) -> str:
        """Recognize common audio signatures; reject HTML and arbitrary bytes."""

        # MIME headers are supplied by the remote server and are not reliable.
        # Requiring a recognized container/frame signature prevents an HTML
        # error page from being cached as an audio clip even when mislabeled.
        if data.startswith(b"RIFF") and data[8:12] == b"WAVE":
            return ".wav"
        if data.startswith(b"OggS") and len(data) >= 27:
            return ".ogg"
        if data.startswith(b"fLaC"):
            return ".flac"
        if data.startswith((b"#!AMR\n", b"#!AMR-WB\n")):
            return ".amr"
        if data.startswith((b"#!SILK_V3\n", b"\x02#!SILK_V3\n")) and len(data) > 10:
            return ".silk"
        if data.startswith(b"SILK") and len(data) >= 8:
            return ".silk"
        if data.startswith(b"ID3") and len(data) >= 10:
            return ".mp3"
        if VoiceService._looks_like_mp3_frame(data):
            return ".mp3"

        # Don't use audio/* as a substitute for checking the bytes. In
        # particular, several dead APIs return an HTML error document with an
        # audio content type.
        if VoiceService._looks_like_html_or_json(data):
            raise ValueError("语音 API 返回了网页或 JSON 错误内容。")
        _ = content_type
        raise ValueError("返回内容不是可识别的音频格式。")

    @staticmethod
    def _looks_like_mp3_frame(data: bytes) -> bool:
        if len(data) < 4 or data[0] != 0xFF or data[1] & 0xE0 != 0xE0:
            return False
        version = (data[1] >> 3) & 0b11
        layer = (data[1] >> 1) & 0b11
        bitrate_index = (data[2] >> 4) & 0b1111
        sample_rate_index = (data[2] >> 2) & 0b11
        return (
            version != 0b01
            and layer != 0b00
            and bitrate_index not in (0, 0b1111)
            and sample_rate_index != 0b11
        )

    @staticmethod
    def _looks_like_html_or_json(data: bytes) -> bool:
        sample = data[:256].lstrip(b"\xef\xbb\xbf\x00\t\r\n ").lower()
        return sample.startswith((b"<!doctype html", b"<html", b"<?xml", b"{", b"["))

    def cleanup_cache(self) -> None:
        files = sorted(
            [item for item in self.cache_dir.glob("voice_*") if item.is_file()],
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        )
        for item in files[self.cache_max_files() :]:
            try:
                item.unlink()
            except OSError:
                pass

    async def build_chain(self) -> list[Any]:
        path = await self.download_voice()
        return [Comp.Record.fromFileSystem(str(path))]

    async def send_to_event(self, event: Any) -> str:
        if not self.tool_enabled():
            return "随机语音 LLM 工具当前未启用。"
        if not self.enabled():
            return "随机语音功能当前未启用。"
        try:
            chain = await self.build_chain()
            await event.send(event.chain_result(chain))
        except Exception as exc:  # noqa: BLE001 - convert download and platform errors to a tool result
            logger.warning("[HelperTools] send random voice failed: %s", exc)
            return f"随机语音发送失败: {exc}"
        return "随机语音已发送。"
