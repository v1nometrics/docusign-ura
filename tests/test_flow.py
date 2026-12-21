import base64
import hashlib
import hmac
import json
import unittest
from unittest.mock import Mock, patch

from ura import cloud as c
from ura.core import advance, validate


class Flow(unittest.TestCase):
    def test_validation(self):
        for email in ("", "no-domain", "foo@bar", "bad\n@example.org"):
            with self.assertRaises(ValueError):
                validate("Ada", email, "Offer")

    def test_terminal(self):
        self.assertFalse(advance("completed", "delivered"))
        self.assertFalse(advance("declined", "completed"))
        self.assertFalse(advance("sent", "sent"))
        self.assertTrue(advance("sent", "completed"))

    def test_webhook(self):
        body = json.dumps(
            {
                "event": "envelope-completed",
                "data": {"accountId": "a", "envelopeId": "e"},
            }
        ).encode()
        sig = base64.b64encode(hmac.digest(b"key", body, hashlib.sha256)).decode()
        event = {"headers": {}, "body": body.decode()}
        with (
            patch.object(c, "settings", return_value={"hmac": "key", "account": "a"}),
            patch.object(c, "update") as update,
        ):
            self.assertEqual(c.webhook(event, None)["statusCode"], 401)
            event["headers"]["X-DocuSign-Signature-2"] = sig
            event["body"] += " "
            self.assertEqual(c.webhook(event, None)["statusCode"], 401)
            update.assert_not_called()
            event.update(body=base64.b64encode(body).decode(), isBase64Encoded=True)
            self.assertEqual(c.webhook(event, None)["statusCode"], 200)
            update.assert_called_once_with("e", "completed")

    def test_batch(self):
        with patch.object(c, "process", side_effect=[ValueError(), None]) as run:
            with self.assertRaises(RuntimeError):
                c.processor({"Records": [1, 2]}, None)
            self.assertEqual(run.call_count, 2)

    def test_exact_version(self):
        s3 = Mock()
        s3.get_object.return_value = {"Metadata": {}, "ContentLength": 1}
        with (
            patch.object(c, "client", return_value=s3),
            patch.dict("os.environ", {"BUCKET": "docs"}),
        ):
            with self.assertRaises(ValueError):
                c.process(
                    {
                        "s3": {
                            "bucket": {"name": "docs"},
                            "object": {"key": "inbox/a+b.pdf", "versionId": "v"},
                        }
                    }
                )
            s3.get_object.assert_called_once_with(
                Bucket="docs", Key="inbox/a b.pdf", VersionId="v"
            )

    def test_sheets_snapshot(self):
        from ura.__main__ import export

        with (
            patch("ura.__main__.table") as table,
            patch("gspread.service_account") as service,
        ):
            db = table.return_value
            db.scan.side_effect = [
                {"Items": [{"id": "upload#foo"}], "LastEvaluatedKey": {"id": "foo"}},
                {
                    "Items": [
                        dict(
                            id="e1",
                            upload="k",
                            name="A",
                            email="a@example.com",
                            title="=sample",
                            updated="now",
                            status="sent",
                        )
                    ]
                },
            ]
            sheet = service.return_value.open_by_key.return_value.worksheet.return_value
            sheet.row_count = 100
            export("mock")
            self.assertTrue(sheet.update.call_args.kwargs["raw"])
            self.assertEqual(sheet.update.call_args.args[0][1][1], "=sample")
            sheet.batch_clear.assert_called_once_with(["A3:F100"])
