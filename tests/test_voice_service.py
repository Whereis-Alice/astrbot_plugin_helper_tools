from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from astrbot_plugin_helper_tools import voice_service as voice_module
from astrbot_plugin_helper_tools.voice_service import VoiceService


def _silk_clip() -> bytes:
    # SILK V3's standard file header followed by a minimal payload marker.
    return b"#!SILK_V3\n\x00\x01\x02\x03"


class VoiceServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.data_dir = Path(self.temp_dir.name)

    def service(self, config: dict[str, Any] | None = None) -> VoiceService:
        return VoiceService(config or {"voice": {}}, self.data_dir)

    async def test_local_library_clip_is_selected_without_calling_remote_api(self) -> None:
        service = self.service()
        clip = service.library_dir() / "sample.silk"
        clip.write_bytes(_silk_clip())

        with patch.object(voice_module, "fetch_bytes") as fetch_bytes:
            path = await service.download_voice()

        self.assertEqual(path, clip)
        fetch_bytes.assert_not_called()

    async def test_empty_library_without_custom_api_has_actionable_error(self) -> None:
        service = self.service()

        with self.assertRaisesRegex(FileNotFoundError, "本地语音库为空"):
            await service.download_voice()

    async def test_saved_dead_default_url_is_ignored(self) -> None:
        service = self.service(
            {"voice": {"api_url": "http://api.ocoa.cn/api/hjm.php?type=audio"}}
        )

        with patch.object(voice_module, "fetch_bytes") as fetch_bytes:
            with self.assertRaisesRegex(FileNotFoundError, "本地语音库为空"):
                await service.download_voice()

        fetch_bytes.assert_not_called()

    async def test_custom_api_returns_valid_silk_and_is_cached(self) -> None:
        service = self.service({"voice": {"api_url": "https://voice.example/clip"}})

        async def fake_fetch_bytes(*args: Any, **kwargs: Any) -> tuple[bytes, str]:
            return _silk_clip(), "audio/mpeg"

        with patch.object(voice_module, "fetch_bytes", side_effect=fake_fetch_bytes):
            path = await service.download_voice()

        self.assertEqual(path.suffix, ".silk")
        self.assertEqual(path.read_bytes(), _silk_clip())
        self.assertEqual(path.parent, service.cache_dir)

    async def test_html_error_with_audio_mime_is_rejected_and_not_cached(self) -> None:
        service = self.service({"voice": {"api_url": "https://voice.example/clip"}})

        async def fake_fetch_bytes(*args: Any, **kwargs: Any) -> tuple[bytes, str]:
            return b"<!DOCTYPE html><html><body>not found</body></html>", "audio/mpeg"

        with patch.object(voice_module, "fetch_bytes", side_effect=fake_fetch_bytes):
            with self.assertRaisesRegex(ValueError, "网页或 JSON"):
                await service.download_voice()

        self.assertEqual(list(service.cache_dir.iterdir()), [])

    async def test_arbitrary_bytes_are_rejected_even_with_audio_mime(self) -> None:
        service = self.service({"voice": {"api_url": "https://voice.example/clip"}})

        async def fake_fetch_bytes(*args: Any, **kwargs: Any) -> tuple[bytes, str]:
            return b"this is not an audio file", "audio/mpeg"

        with patch.object(voice_module, "fetch_bytes", side_effect=fake_fetch_bytes):
            with self.assertRaisesRegex(ValueError, "可识别的音频格式"):
                await service.download_voice()

        self.assertEqual(list(service.cache_dir.iterdir()), [])

    def test_commands_remain_available_when_trigger_words_are_empty(self) -> None:
        service = self.service({"voice": {"trigger_keywords": []}})

        self.assertTrue(service.should_handle_message("/voice_meme"))
        self.assertFalse(service.should_handle_message("哈基米"))

    def test_standard_silk_header_is_recognized(self) -> None:
        self.assertEqual(VoiceService._audio_suffix(_silk_clip(), ""), ".silk")

    def test_qq_silk_header_is_recognized(self) -> None:
        self.assertEqual(VoiceService._audio_suffix(b"\x02" + _silk_clip(), ""), ".silk")

    def test_library_skips_error_pages_and_empty_files(self) -> None:
        service = self.service()
        directory = service.library_dir()
        (directory / "empty.mp3").touch()
        (directory / "error.mp3").write_text("<html>unavailable</html>", encoding="utf-8")
        (directory / "readme.txt").write_text("instructions", encoding="utf-8")
        clip = directory / "good.SILK"
        clip.write_bytes(_silk_clip())

        self.assertEqual(service.local_voice_files(), [clip])

    def test_valid_mp3_frame_header_is_recognized(self) -> None:
        self.assertEqual(VoiceService._audio_suffix(b"\xff\xfb\x90\x00" + bytes(24), ""), ".mp3")

    def test_invalid_frame_header_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            VoiceService._audio_suffix(b"\xff\xff\xff\xff", "audio/mpeg")


if __name__ == "__main__":
    unittest.main()
