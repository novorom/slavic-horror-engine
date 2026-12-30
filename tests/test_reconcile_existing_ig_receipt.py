"""Offline regression tests for read-only Instagram receipt reconciliation."""
import contextlib
import io
import os
import unittest
from unittest.mock import patch
from scripts import publish_instagram_reel as app

POST = "a" * 24
ACC = "b" * 24
SOURCE = "1234"
URL = "https://www.instagram.com/reel/LOCAL_TEST/"
ENV = {"ZERNIO_API_KEY": "offline-test-only", "ZERNIO_INSTAGRAM_ACCOUNT_ID": ACC}

def fixture(status="published", account=ACC, source=SOURCE):
    return {"post": {"_id": POST, "metadata": {"sourceRepository": app.REPOSITORY, "sourceRunId": source},
        "platforms": [{"platform": "instagram", "accountId": account, "status": status,
                       "platformPostUrl": URL if status == "published" else None}]}}

class ReceiptTests(unittest.TestCase):
    def invoke(self, replies, extra=None, post=POST):
        methods = []
        def call(method, path, *args, **kwargs):
            methods.append(method)
            self.assertEqual((method, path), ("GET", "/posts/" + POST))
            return replies.pop(0)
        out, err = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, ENV, clear=True), patch.object(app, "Zernio") as client, \
             patch.object(app.time, "sleep"), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            client.return_value.json_call.side_effect = call
            code = app.main(["--source-run-id", SOURCE, "--check-post-id", post] + (extra or []))
            client.return_value.upload.assert_not_called()
        return code, methods, out.getvalue(), err.getvalue()

    def test_published(self):
        code, methods, out, _ = self.invoke([fixture()])
        self.assertEqual((code, methods), (0, ["GET"]))
        self.assertIn(URL, out)

    def test_pending_then_published(self):
        self.assertEqual(self.invoke([fixture("pending"), fixture()])[:2], (0, ["GET", "GET"]))

    def test_timeout_remains_unconfirmed(self):
        code, methods, out, err = self.invoke([fixture("pending") for _ in range(6)])
        self.assertEqual((code, methods), (1, ["GET"] * 6))
        self.assertNotIn(URL, out)
        self.assertIn("Do not repost", err)

    def test_reject_wrong_source(self):
        self.assertEqual(self.invoke([fixture(source="999")])[:2], (1, ["GET"]))

    def test_reject_wrong_account(self):
        self.assertEqual(self.invoke([fixture(account="c" * 24)])[:2], (1, ["GET"]))

    def test_reject_absent_metadata(self):
        obj = fixture()
        del obj["post"]["metadata"]
        self.assertEqual(self.invoke([obj])[:2], (1, ["GET"]))

    def test_invalid_id_and_mixed_mode_no_requests(self):
        for bad in ["", "not-a-post"]:
            self.assertEqual(self.invoke([], post=bad)[:2], (1, []))
        self.assertEqual(self.invoke([], extra=["--live"])[:2], (1, []))

if __name__ == "__main__":
    unittest.main()
