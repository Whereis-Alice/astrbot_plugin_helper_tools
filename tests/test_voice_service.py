from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

from astrbot_plugin_helper_tools import voice_service as voice_module
from astrbot_plugin_helper_tools.voice_service import VoiceService


class VoiceServiceTests(unittest.IsolatedAsyncioTestCase):
    def _service(self, root: Path, config: dict | None = None) -> VoiceService:
        return VoiceService(config or {"voice": {}}, root)

    async def test_primary_source_success_does_not_call_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            service = self._service(Path(temp_dir))
            expected = Path(temp_dir) / "primary.mp3"
            service.local_voice_files = list  # type: ignore[method-assign]
            service._download_elaina = AsyncMock(return_value=expected)  # type: ignore[method-assign]
            service._download_tangdouz = AsyncMock()  # type: ignore[method-assign]

            result = await service.download_voice()

            self.assertEqual(result, expected)
            service._download_elaina.assert_awaited_once()
            service._download_tangdouz.assert_not_awaited()

    async def test_primary_failure_uses_tangdouz_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            service = self._service(Path(temp_dir))
            expected = Path(temp_dir) / "fallback.mp3"
            service.local_voice_files = list  # type: ignore[method-assign]
            service._download_elaina = AsyncMock(side_effect=OSError("Elaina unavailable"))  # type: ignore[method-assign]
            service._download_tangdouz = AsyncMock(return_value=expected)  # type: ignore[method-assign]

            result = await service.download_voice()

            self.assertEqual(result, expected)
            service._download_elaina.assert_awaited_once()
            service._download_tangdouz.assert_awaited_once()

    async def test_tangdouz_link_is_downloaded_and_detected_by_content(self) -> None:
        response = b"http://file.tangdouz.com/hjmsong/example.amr"
        # The provider uses an .amr suffix and audio/amr header for MP3 bytes.
        audio = b"ID3\x04\x00\x00\x00\x00\x00\x00sample"
        with tempfile.TemporaryDirectory() as temp_dir:
            service = self._service(Path(temp_dir))
            with patch.object(
                voice_module,
                "_fetch_provider_bytes",
                new=AsyncMock(side_effect=[(response, "text/plain"), (audio, "audio/amr")]),
            ) as fetch:
                path = await service._download_tangdouz()

            self.assertEqual(path.suffix, ".mp3")
            self.assertEqual(path.read_bytes(), audio)
            self.assertEqual(fetch.await_count, 2)
            first_call, second_call = fetch.await_args_list
            self.assertEqual(first_call.args[0], voice_module.FALLBACK_HAKIMI_API)
            self.assertEqual(first_call.kwargs["hosts"], {"api.tangdouz.com"})
            self.assertEqual(second_call.args[0], "https://file.tangdouz.com/hjmsong/example.amr")
            self.assertEqual(second_call.kwargs["hosts"], {"file.tangdouz.com"})

    async def test_tangdouz_rejects_non_https_or_untrusted_links(self) -> None:
        with self.assertRaisesRegex(ValueError, "不受信任"):
            voice_module._validate_provider_url(
                "http://file.tangdouz.com/hjmsong/example.amr",
                hosts={"file.tangdouz.com"},
            )
        with self.assertRaisesRegex(ValueError, "不受信任"):
            voice_module._validate_provider_url(
                "https://127.0.0.1/secret",
                hosts={"file.tangdouz.com"},
            )

    def test_tangdouz_response_must_be_one_utf8_url(self) -> None:
        self.assertEqual(
            VoiceService._parse_tangdouz_url(b"https://file.tangdouz.com/a.amr\n"),
            "https://file.tangdouz.com/a.amr",
        )
        self.assertEqual(
            VoiceService._parse_tangdouz_url(b"http://file.tangdouz.com:80/hjmsong/a.amr"),
            "https://file.tangdouz.com/hjmsong/a.amr",
        )
        for invalid in (b"", b"https://file.tangdouz.com/a\nhttps://evil.test/b", b"\xff"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                VoiceService._parse_tangdouz_url(invalid)

    def test_tangdouz_rejects_other_http_hosts_and_credentials(self) -> None:
        for url in (
            b"http://localhost/private",
            b"http://file.tangdouz.com.evil.test/a.amr",
            b"http://file.tangdouz.com:8080/a.amr",
            b"https://user:password@file.tangdouz.com/a.amr",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                VoiceService._parse_tangdouz_url(url)

    async def test_builtin_sources_precede_local_library(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            service = self._service(Path(temp_dir))
            local = Path(temp_dir) / "local.mp3"
            service.local_voice_files = lambda: [local]  # type: ignore[method-assign]
            service._download_elaina = AsyncMock(return_value=Path(temp_dir) / "primary.mp3")  # type: ignore[method-assign]
            service._download_tangdouz = AsyncMock()  # type: ignore[method-assign]
            self.assertNotEqual(await service.download_voice(), local)
            service._download_tangdouz.assert_not_awaited()

    async def test_both_providers_failing_uses_local_library(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            service = self._service(Path(temp_dir))
            local = Path(temp_dir) / "local.mp3"
            service.local_voice_files = lambda: [local]  # type: ignore[method-assign]
            service._download_elaina = AsyncMock(side_effect=OSError("unavailable"))  # type: ignore[method-assign]
            service._download_tangdouz = AsyncMock(side_effect=OSError("unavailable"))  # type: ignore[method-assign]
            self.assertEqual(await service.download_voice(), local)

    async def test_all_sources_failing_reports_error_without_cached_garbage(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            service = self._service(Path(temp_dir))
            with patch.object(
                voice_module, "_fetch_provider_bytes", new=AsyncMock(return_value=(b"<html>error", "audio/amr"))
            ), self.assertRaisesRegex(RuntimeError, "线上语音源也不可用"):
                await service.download_voice()
            self.assertEqual(list(service.cache_dir.iterdir()), [])

    async def test_tangdouz_rejects_malformed_link_before_audio_download(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            service = self._service(Path(temp_dir))
            with patch.object(
                voice_module,
                "_fetch_provider_bytes",
                new=AsyncMock(return_value=(b"not-a-url", "text/plain")),
            ) as fetch, self.assertRaisesRegex(ValueError, "不受信任"):
                await service._download_tangdouz()
            fetch.assert_awaited_once()

    def test_audio_suffix_uses_signatures_and_rejects_error_pages(self) -> None:
        self.assertEqual(VoiceService._audio_suffix(b"ID3\x04\x00\x00\x00\x00\x00\x00", "audio/amr"), ".mp3")
        self.assertEqual(VoiceService._audio_suffix(b"#!AMR\n", "audio/amr"), ".amr")
        self.assertEqual(VoiceService._audio_suffix(b"fLaC\x00", "application/octet-stream"), ".flac")
        with self.assertRaisesRegex(ValueError, "网页或 JSON"):
            VoiceService._audio_suffix(b"<!DOCTYPE html><html>service unavailable", "audio/mpeg")
        with self.assertRaisesRegex(ValueError, "可识别的音频格式"):
            VoiceService._audio_suffix(b"garbage", "audio/mpeg")


def _silk_clip() -> bytes:
    # SILK V3's standard file header followed by a minimal payload marker.
    return b"#!SILK_V3\n\x00\x01\x02\x03"


class VoiceCompatibilityTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.data_dir = Path(self.temp_dir.name)

    def service(self, config: dict[str, Any] | None = None) -> VoiceService:
        service = VoiceService(config or {"voice": {}}, self.data_dir)
        service._download_elaina = AsyncMock(side_effect=OSError("unavailable"))
        service._download_tangdouz = AsyncMock(side_effect=OSError("unavailable"))
        return service

    async def test_local_library_clip_is_selected_after_builtin_sources_fail(self) -> None:
        service = self.service()
        clip = service.library_dir() / "sample.silk"
        clip.write_bytes(_silk_clip())

        with patch.object(voice_module, "fetch_bytes") as fetch_bytes:
            path = await service.download_voice()

        self.assertEqual(path, clip)
        fetch_bytes.assert_not_called()

    async def test_empty_library_without_custom_api_has_actionable_error(self) -> None:
        service = self.service()

        with self.assertRaisesRegex(RuntimeError, "线上语音源也不可用"):
            await service.download_voice()

    async def test_saved_dead_default_url_is_ignored(self) -> None:
        service = self.service(
            {"voice": {"api_url": "http://api.ocoa.cn/api/hjm.php?type=audio"}}
        )

        with patch.object(voice_module, "fetch_bytes") as fetch_bytes, self.assertRaisesRegex(RuntimeError, "线上语音源也不可用"):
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

        with patch.object(voice_module, "fetch_bytes", side_effect=fake_fetch_bytes), self.assertRaisesRegex(RuntimeError, "网页或 JSON"):
            await service.download_voice()

        self.assertEqual(list(service.cache_dir.iterdir()), [])

    async def test_arbitrary_bytes_are_rejected_even_with_audio_mime(self) -> None:
        service = self.service({"voice": {"api_url": "https://voice.example/clip"}})

        async def fake_fetch_bytes(*args: Any, **kwargs: Any) -> tuple[bytes, str]:
            return b"this is not an audio file", "audio/mpeg"

        with patch.object(voice_module, "fetch_bytes", side_effect=fake_fetch_bytes), self.assertRaisesRegex(RuntimeError, "可识别的音频格式"):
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
