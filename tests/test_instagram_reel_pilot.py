"""Reel routing, write gates and published-link reporting without live access."""
import contextlib
from datetime import datetime, timedelta, timezone
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("reel", ROOT / "scripts" / "publish_instagram_reel.py")
reel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reel)
ACCOUNT = "66b2e19d8c3f5a7e9d0b1c2d"
HANDLE = "folklore_test"
SOURCE = "12345"


def run_fixture():
    return {
        "id": int(SOURCE), "name": reel.SOURCE_NAME, "path": reel.SOURCE_PATH,
        "repository": {"full_name": reel.REPOSITORY}, "head_repository": {"full_name": reel.REPOSITORY},
        "head_branch": "master", "event": "schedule", "status": "completed", "conclusion": "success",
        "head_sha": "a" * 40, "run_attempt": 1, "created_at": datetime.now(timezone.utc).isoformat(),
    }


class MockApi:
    def __init__(self):
        self.calls = []
        self.account = {"_id": ACCOUNT, "platform": "instagram", "isActive": True, "username": HANDLE}
        self.storage = "https://example.r2.cloudflarestorage.com/temp/abc.mp4?signature=hidden"
        self.public = "https://media.zernio.com/temp/abc.mp4"
        self.result = {"platform": "instagram", "status": "published", "accountId": {"_id": ACCOUNT},
                       "platformPostUrl": "https://www.instagram.com/reel/Ab12_/"}

    def json_call(self, method, path, body=None, *, idempotency_key=None):
        self.calls.append((method, path, body, idempotency_key))
        if path.startswith("/accounts?"):
            return {"accounts": [self.account]}
        if path == "/media/presign":
            return {"uploadUrl": self.storage, "publicUrl": self.public}
        if path == "/posts":
            return {"post": {"status": "published", "platforms": [self.result]}}
        raise AssertionError("Unexpected endpoint")

    def upload(self, url, path):
        self.calls.append(("PUT", url, path, None))


class PilotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.mp4 = self.root / "video.mp4"
        self.mp4.write_bytes(b"mp4-data-for-mocked-network")
        self.caption = "La casa de Baba Yagá.\n\n#BabaYaga #FolcloreEslavo"
        (self.root / "instagram.txt").write_text(self.caption, encoding="utf-8")
        self.run = self.root / "run.json"
        self.run.write_text(json.dumps(run_fixture()), encoding="utf-8")
        self.args = ["--source-run-id", SOURCE, "--run-json", str(self.run), "--artifact", str(self.root)]
        self.api = MockApi()

    def post(self):
        return reel.publish_reel(self.api, self.mp4, self.caption, SOURCE, ACCOUNT, "@" + HANDLE.upper())

    def test_waits_for_delayed_permalink_using_only_reads(self):
        post_id = "1" * 24
        pending = {"platform": "instagram", "accountId": ACCOUNT, "status": "publishing"}
        released = pending | {"status": "published", "platformPostUrl": "https://www.instagram.com/reel/Ab12_/"}
        started = {"post": {"_id": post_id, "status": "publishing", "platforms": [pending]}}
        live = {"post": {"_id": post_id, "status": "published", "platforms": [released]}}
        calls = []
        def read(path):
            calls.append(path)
            return live if len(calls) == 2 else started
        with patch.object(reel.time, "sleep"):
            self.assertEqual(reel.confirm_reel(read, started, ACCOUNT), released["platformPostUrl"])
        self.assertEqual(calls, ["/posts/" + post_id] * 2)

    def test_bounded_wait_and_wrong_post_id(self):
        post_id = "1" * 24
        pending = {"post": {"_id": post_id, "status": "publishing",
                            "platforms": [{"platform": "instagram", "accountId": ACCOUNT, "status": "publishing"}]}}
        with patch.object(reel.time, "sleep") as sleep:
            with self.assertRaisesRegex(reel.PilotError, "still unconfirmed"):
                reel.confirm_reel(lambda _: pending, pending, ACCOUNT)
            self.assertEqual(sleep.call_count, 5)
            with self.assertRaisesRegex(reel.PilotError, "post ID did not match"):
                reel.confirm_reel(lambda _: {"post": pending["post"] | {"_id": "2" * 24}}, pending, ACCOUNT)

    def test_terminal_failure_does_not_poll(self):
        response = {"post": {"_id": "1" * 24, "status": "failed",
                             "platforms": [{"platform": "instagram", "accountId": ACCOUNT, "status": "failed"}]}}
        def never_read(_):
            self.fail("A terminal failure must not poll")
        with self.assertRaisesRegex(reel.PilotError, "publication failed"):
            reel.confirm_reel(never_read, response, ACCOUNT)

    def test_explicit_extra_can_publish_but_ordinary_manual_dispatch_cannot(self):
        extra = run_fixture() | {"event": "workflow_dispatch", "name": reel.EXTRA_TITLE, "display_title": reel.EXTRA_TITLE}
        reel.validate_run(extra, SOURCE, live=True)
        with self.assertRaises(reel.PilotError):
            reel.validate_run(extra | {"display_title": reel.SOURCE_NAME}, SOURCE, live=True)

    def test_manual_recovery_is_only_for_the_verified_unsent_run(self):
        env = {"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REF": "refs/heads/master",
               "GITHUB_RUN_ATTEMPT": "1", "FOLKLORE_INSTAGRAM_REELS_ENABLED": "true",
               "FOLKLORE_INSTAGRAM_RECOVERY_APPROVED": "true"}
        self.assertTrue(reel.live_invocation(reel.RECOVERY_SOURCE, env))
        self.assertFalse(reel.live_invocation(SOURCE, env))
        for field in ("GITHUB_REF", "GITHUB_RUN_ATTEMPT", "FOLKLORE_INSTAGRAM_RECOVERY_APPROVED",
                      "FOLKLORE_INSTAGRAM_REELS_ENABLED"):
            self.assertFalse(reel.live_invocation(reel.RECOVERY_SOURCE, env | {field: ""}))

    def test_routes_one_original_video_and_caption_to_exact_account(self):
        self.assertEqual(self.post(), "https://www.instagram.com/reel/Ab12_/")
        self.assertEqual([x[0] for x in self.api.calls], ["GET", "POST", "PUT", "POST"])
        self.assertIn("search=" + ACCOUNT, self.api.calls[0][1])
        self.assertEqual(self.api.calls[1][2], {"filename": "folklore-12345.mp4", "contentType": "video/mp4",
                                               "size": self.mp4.stat().st_size})
        self.assertEqual(self.api.calls[2][2], self.mp4)
        body, key = self.api.calls[-1][2:]
        self.assertEqual(body["content"], self.caption)
        self.assertEqual(body["platforms"], [{"platform": "instagram", "accountId": ACCOUNT, "platformSpecificData": {"isAiGenerated": True}}])
        self.assertEqual(body["mediaItems"], [{"url": self.api.public, "type": "video"}])
        self.assertIs(body["publishNow"], True)
        self.api.public = "https://media.zernio.com/temp/another-upload.mp4"
        self.post()
        self.assertEqual(key, self.api.calls[-1][3])

    def test_wrong_handle_id_platform_or_inactive_means_no_write(self):
        for field, value in (("username", "other"), ("_id", "f" * 24), ("platform", "tiktok"), ("isActive", False)):
            with self.subTest(field=field):
                self.api = MockApi()
                self.api.account[field] = value
                with self.assertRaises(reel.PilotError):
                    self.post()
                self.assertEqual([x[0] for x in self.api.calls], ["GET"])

    def test_account_missing_from_response_does_not_confirm_publication(self):
        self.api.result.pop("accountId")
        with self.assertRaises(reel.PilotError):
            self.post()
        self.assertEqual(sum(call[1] == "/posts" for call in self.api.calls), 1)

    def test_rejects_non_zernio_storage_without_upload(self):
        self.api.storage = "https://r2.cloudflarestorage.com.example.org/video.mp4"
        with self.assertRaises(reel.PilotError):
            self.post()
        self.assertEqual([x[0] for x in self.api.calls], ["GET", "POST"])

    def test_untrusted_or_stale_source_never_passes_live_validation(self):
        for field, override in (("head_repository", {"full_name": "evil/fork"}), ("head_branch", "feature"),
                                ("path", "other.yml"), ("event", "workflow_dispatch"), ("run_attempt", 2),
                                ("created_at", (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat())):
            with self.subTest(field=field), self.assertRaises(reel.PilotError):
                reel.validate_run(run_fixture() | {field: override}, SOURCE, live=True)

    def test_manual_dry_run_never_constructs_api_client_even_when_key_present(self):
        with patch.object(reel, "artifact_files", return_value=(self.mp4, self.caption)), \
                patch.object(reel, "Zernio") as api, patch.dict(os.environ, {"ZERNIO_API_KEY": "not-used"}), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(reel.main(self.args), 0)
            api.assert_not_called()
            self.assertIn("No Zernio calls", out.getvalue())

    def test_manual_live_and_rerun_are_rejected(self):
        for event, attempt in (("workflow_dispatch", "1"), ("workflow_run", "2")):
            with self.subTest(event=event), patch.dict(os.environ, {
                    "FOLKLORE_INSTAGRAM_REELS_ENABLED": "true", "GITHUB_EVENT_NAME": event,
                    "GITHUB_RUN_ATTEMPT": attempt}), patch.object(reel, "Zernio") as api, \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(reel.main(self.args + ["--live"]), 1)
                api.assert_not_called()

    def test_presigned_put_does_not_send_zernio_authorization_header(self):
        client = reel.Zernio("test-only-token")
        with patch.object(client.opener, "open") as opener:
            opener.return_value.__enter__.return_value.status = 200
            client.upload(self.api.storage, self.mp4)
            request = opener.call_args.args[0]
            self.assertEqual(request.get_method(), "PUT")
            self.assertIsNone(request.get_header("Authorization"))
            self.assertEqual(request.get_header("Content-length"), str(self.mp4.stat().st_size))

    def test_hashtag_count_and_description_are_required_before_probe(self):
        for caption, message in (
            ("Una leyenda eslava sin etiquetas.", "1 to 5 hashtags"),
            ("La leyenda. #A #B #C #D #E #F", "1 to 5 hashtags"),
            ("#Leshy #FolcloreEslavo 👻 — 123", "description beyond hashtags"),
        ):
            with self.subTest(caption=caption), patch.object(reel.subprocess, "run") as probe:
                (self.root / "instagram.txt").write_text(caption, encoding="utf-8")
                with self.assertRaisesRegex(reel.PilotError, message):
                    reel.artifact_files(self.root)
                probe.assert_not_called()

    def test_spanish_caption_is_unchanged_for_one_to_five_tags(self):
        for tags in ("#Leshy", "#Leshy #FolcloreEslavo #CuentosDeTerror #Leyendas #Misterió"):
            with self.subTest(tags=tags):
                self.caption = "¿Quién protege el bosque eslavo? El guardián de la linterna.\n\n" + tags
                self.post()
                self.assertEqual(self.api.calls[-1][2]["content"], self.caption)

    def test_invalid_caption_is_never_sent_directly(self):
        self.caption = "El guardián del bosque."
        with self.assertRaisesRegex(reel.PilotError, "1 to 5 hashtags"):
            self.post()
        self.assertEqual(self.api.calls, [])

    def test_missing_caption_is_rejected_before_probe(self):
        (self.root / "instagram.txt").unlink()
        with patch.object(reel.subprocess, "run") as probe, self.assertRaises(reel.PilotError):
            reel.artifact_files(self.root)
        probe.assert_not_called()


if __name__ == "__main__":
    unittest.main()
