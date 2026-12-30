import os
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import subprocess

from scripts import telegram_folklore as mod


class Delivery(unittest.TestCase):
    def setUp(self):
        self.bot = {"is_bot": True, "username": mod.BOT, "id": 123}
        self.chat = {"type": "supergroup", "id": mod.CHAT, "username": mod.HANDLE}
        self.member = {"status": "administrator", "user": {"id": 123}}
        self.receipt = {"message_id": 45, "chat": {"id": mod.CHAT}, "video": {"file_id": "test"}}
        self.refs = set()
        self.sends = []

    def tg(self, method, fields=None, movie=None):
        if method == "sendVideo":
            self.sends.append((fields["chat_id"], movie))
        return {"getMe": self.bot, "getChat": self.chat,
                "getChatMember": self.member, "sendVideo": self.receipt}[method]

    def claim(self, key, sha):
        if key in self.refs:
            return False
        self.refs.add(key)
        return True

    def go(self, source_id="12", media=b"movie", youtube_id="wwOfIArZe4g"):
        return mod.publish(self.tg, self.claim, self.claim, source_id, youtube_id, "a"*40, media, "story")

    def test_sent_receipt_and_durable_duplicate_guards(self):
        self.assertIn("https://t.me/skazochki_roman/45", self.go())
        self.assertIn("already claimed", self.go())
        self.assertIn("already claimed", self.go("13", media=b"other"))
        self.assertIn("matching rendered media", self.go("14", youtube_id="llJbiq5Jxy8"))
        with self.assertRaises(mod.Stop):
            self.go("15", youtube_id="")
        self.assertEqual(self.sends, [(mod.CHAT, b"movie")])
        self.assertIn("telegram-folklore-v1/confirmed/12/45", self.refs)

    def test_wrong_bot(self):
        self.bot["username"] = "other_bot"
        with self.assertRaises(mod.Stop):
            self.go()
        self.assertEqual(self.refs, set())
        self.assertEqual(self.sends, [])

    def test_wrong_destination_id_or_handle(self):
        for field, value in [("id", -1001234567890), ("username", "old_channel"), ("type", "channel")]:
            with self.subTest(field=field), patch.dict(self.chat, {field: value}):
                with self.assertRaises(mod.Stop):
                    self.go()
        self.assertEqual(self.refs, set())
        self.assertEqual(self.sends, [])

    def test_member_without_explicit_send_permission(self):
        self.member["status"] = "member"
        with self.assertRaises(mod.Stop):
            self.go()
        self.chat["permissions"] = {"can_send_videos": True}
        self.assertIn("/45", self.go())

    def test_uncertain_send_keeps_claim(self):
        orig = self.tg
        def uncertain(method, fields=None, movie=None):
            data = orig(method, fields, movie)
            if method == "sendVideo":
                raise mod.Stop("timeout")
            return data
        with patch.object(self, "tg", uncertain):
            with self.assertRaises(mod.Stop):
                self.go()
        self.assertIn("already claimed", self.go())
        self.assertEqual(len(self.sends), 1)
        self.assertFalse(any("confirmed" in r for r in self.refs))

    def test_bad_receipt_keeps_claim(self):
        self.receipt["chat"]["id"] = 123
        with self.assertRaises(mod.Stop):
            self.go()
        self.assertIn("already claimed", self.go())
        self.assertEqual(len(self.sends), 1)

    def test_validated_provenance_and_cutover(self):
        raw = dict(id=12, path=mod.PATH, head_repository={"full_name": mod.REPO},
                   head_branch="master", event="schedule", status="completed", conclusion="success",
                   run_attempt=1, head_sha="a"*40, created_at="2026-12-14T20:00:00Z")
        mod.validate_run(raw, "12", "2026-12-14T19:00:00Z", datetime.fromisoformat("2026-12-14T21:00:00Z"))
        with self.assertRaises(mod.Stop):
            mod.validate_run(raw, "12", "2026-12-15T00:00:00Z")
        for patch_data in ({"event":"workflow_dispatch"}, {"conclusion":"failure"}, {"run_attempt":2},
                           {"head_branch":"feature"}, {"head_repository":{"full_name":"another/fork"}},
                           {"path":"other.yml"}, {"id":15}):
            with self.subTest(patch_data=patch_data), self.assertRaises(mod.Stop):
                mod.validate_run(raw | patch_data, "12", "")

    def test_offline_real_media_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=120x160:d=0.25",
                            "-f", "lavfi", "-i", "sine=d=0.25", "-c:v", "libx264", "-c:a", "aac",
                            str(tmp / "video.mp4")], check=True, capture_output=True)
            cap = tmp / "instagram.txt"
            cap.write_text("Historia", encoding="utf-8")
            self.assertEqual(mod.read_episode(tmp)[1], "Historia")
            cap.write_text("😃"*513, encoding="utf-8")
            with self.assertRaises(mod.Stop):
                mod.read_episode(tmp)


if __name__ == "__main__":
    unittest.main()
