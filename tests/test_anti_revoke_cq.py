from __future__ import annotations

import base64
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from astrbot_plugin_helper_tools.anti_revoke_message import (
    _iter_image_segments,
    _merge_event_image_references,
    normalize_message,
)
from astrbot_plugin_helper_tools.anti_revoke_service import AntiRevokeService
from astrbot_plugin_helper_tools.onebot_compat import reset_compat_caches
from astrbot_plugin_helper_tools.tests.test_anti_revoke_service import (
    TINY_PNG_BASE64,
    FakeBot,
    FakeEvent,
    FakeImageComponent,
)


class CqStringTests(unittest.TestCase):
    def test_preserves_text_image_order_and_decodes_entities_once(self) -> None:
        message = (
            " 前&#91;文&#93;&amp;#91; "
            "[CQ:image,file=a&#44;b&amp;#44;.png,url=https://example.com/a?x=1&amp;y=2]"
            " 后 [CQ:flash,file=flash-id][CQ:mface,url=https://example.com/mface] 尾 "
        )

        normalized = normalize_message(message)

        self.assertEqual(
            normalized,
            [
                {"type": "text", "data": {"text": " 前[文]&#91; "}},
                {
                    "type": "image",
                    "data": {
                        "file": "a,b&#44;.png",
                        "url": "https://example.com/a?x=1&y=2",
                    },
                },
                {"type": "text", "data": {"text": " 后 "}},
                {"type": "flash", "data": {"file": "flash-id"}},
                {"type": "mface", "data": {"url": "https://example.com/mface"}},
                {"type": "text", "data": {"text": " 尾 "}},
            ],
        )
        self.assertEqual(normalize_message(normalized), normalized)

    def test_escaped_cq_code_stays_literal_text(self) -> None:
        normalized = normalize_message("&#91;CQ:image,file=literal&#93;&amp;#91;")

        self.assertEqual(
            normalized,
            [{"type": "text", "data": {"text": "[CQ:image,file=literal]&#91;"}}],
        )
        self.assertEqual(_iter_image_segments(normalized), [])

    def test_component_view_enriches_cq_image_without_duplicating_it(self) -> None:
        event = FakeEvent({}, FakeBot(), [FakeImageComponent(url="https://example.com/a")])

        merged = _merge_event_image_references("前[CQ:image,file=image-id]后", event)

        self.assertEqual([segment["type"] for segment in merged], ["text", "image", "text"])
        self.assertEqual(
            merged[1]["data"], {"file": "image-id", "url": "https://example.com/a"}
        )


class CqCaptureTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        reset_compat_caches()
        self.addCleanup(reset_compat_caches)
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.service = AntiRevokeService(
            {"anti_revoke": {"enabled": True, "target_groups": ["999"]}},
            Path(directory),
        )
        self.addAsyncCleanup(self.service.stop)
        self.fetch = self.enterContext(
            patch(
                "astrbot_plugin_helper_tools.anti_revoke_service.fetch_bytes",
                new_callable=AsyncMock,
                side_effect=AssertionError("unexpected network access"),
            )
        )

    @staticmethod
    def _event(bot: FakeBot, message: object) -> FakeEvent:
        return FakeEvent(
            {
                "post_type": "message",
                "message_type": "group",
                "group_id": 123,
                "message_id": 456,
                "user_id": 789,
                "message": message,
            },
            bot,
        )

    @staticmethod
    def _recall(bot: FakeBot) -> FakeEvent:
        return FakeEvent(
            {
                "post_type": "notice",
                "notice_type": "group_recall",
                "group_id": 123,
                "message_id": 456,
                "user_id": 789,
                "operator_id": 789,
            },
            bot,
        )

    def _assert_restored_picture(self, bot: FakeBot) -> None:
        self.assertEqual(len(bot.sent), 1)
        sent = bot.sent[0][1]["message"]
        self.assertEqual([segment["type"] for segment in sent], ["text", "text", "image", "text"])
        self.assertEqual(sent[1]["data"]["text"], "前 ")
        self.assertEqual(sent[3]["data"]["text"], " 后")
        self.assertEqual(sent[2]["data"]["file"], f"base64://{TINY_PNG_BASE64}")

    async def test_cq_image_flash_and_mface_are_snapshotted_in_order(self) -> None:
        bot = FakeBot()
        cq = "前 " + "间".join(
            f"[CQ:{kind},file=base64://{TINY_PNG_BASE64}]"
            for kind in ("image", "flash", "mface")
        ) + " 后"

        await self.service.handle_event(self._event(bot, cq))
        record = self.service._records["123:456"]

        self.assertEqual(set(record.image_cache_files), {"1", "3", "5"})
        for filename in record.image_cache_files.values():
            self.assertEqual(
                (self.service.cache_dir / filename).read_bytes(),
                base64.b64decode(TINY_PNG_BASE64),
            )
        await self.service.handle_event(self._recall(bot))
        sent = bot.sent[0][1]["message"]
        self.assertEqual(
            [segment["type"] for segment in sent],
            ["text", "text", "image", "text", "image", "text", "image", "text"],
        )
        self.fetch.assert_not_awaited()

    async def test_cq_get_msg_repairs_image_reference(self) -> None:
        bot = FakeBot()
        bot.get_msg = AsyncMock(return_value={
            "message": f"前 [CQ:image,file=base64://{TINY_PNG_BASE64}] 后"
        })

        await self.service.handle_event(self._event(bot, "前 [CQ:image,file=expired-id] 后"))
        await self.service.handle_event(self._recall(bot))

        self._assert_restored_picture(bot)
        self.fetch.assert_not_awaited()

    async def test_recall_cache_miss_recovers_cq_string_from_get_msg(self) -> None:
        bot = FakeBot()
        bot.get_msg = AsyncMock(return_value={
            "group_id": 123,
            "user_id": 789,
            "message": f"前 [CQ:image,file=base64://{TINY_PNG_BASE64}] 后",
        })

        await self.service.handle_event(self._recall(bot))

        self._assert_restored_picture(bot)
        self.fetch.assert_not_awaited()

    async def test_legacy_disk_cq_record_is_normalized_before_recall(self) -> None:
        payload = {
            "group_id": "123",
            "message_id": "456",
            "sender_id": "789",
            "timestamp": int(time.time()),
            "cached_at": time.time(),
            "message": f"前 [CQ:image,file=base64://{TINY_PNG_BASE64}] 后",
        }
        (self.service.cache_dir / "cache_123_456.json").write_text(
            json.dumps(payload), encoding="utf-8"
        )
        bot = FakeBot()

        await self.service.handle_event(self._recall(bot))

        self._assert_restored_picture(bot)
        self.fetch.assert_not_awaited()

    async def test_pre_delete_capture_normalizes_cq_string(self) -> None:
        bot = FakeBot()
        bot.get_msg = AsyncMock(return_value={
            "group_id": 123,
            "user_id": 789,
            "message": f"前 [CQ:image,file=base64://{TINY_PNG_BASE64}] 后",
        })

        await self.service._capture_before_delete(bot, "456")
        await self.service.handle_event(self._recall(bot))

        self._assert_restored_picture(bot)
        self.fetch.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
