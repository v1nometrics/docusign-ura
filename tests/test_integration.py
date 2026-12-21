import base64
import hmac
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from moto import mock_aws

from ura import cloud as c
from ura.__main__ import batch


@mock_aws
@patch.dict(
    os.environ,
    {"AWS_DEFAULT_REGION": "us-east-1", "BUCKET": "ura-test", "TABLE": "ledger"},
)
class Integration(unittest.TestCase):
    def test_delivery(self):
        db = c.table()
        db.meta.client.create_table(
            TableName="ledger",
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        s3 = c.client("s3")
        s3.create_bucket(Bucket="ura-test")
        s3.put_bucket_versioning(
            Bucket="ura-test", VersioningConfiguration={"Status": "Enabled"}
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "batch.csv"
            path.write_text(
                "file,name,email,title\na.pdf,Ada,ada@example.com,First\nb.pdf,Ada,ada@example.com,Second\n"
            )
            (path.parent / "a.pdf").write_bytes(b"%PDF-first")
            (path.parent / "b.pdf").write_bytes(b"%PDF-second")
            records = []
            for item in batch(path):
                result = s3.put_object(Bucket="ura-test", **item)
                records.append(
                    {
                        "s3": {
                            "bucket": {"name": "ura-test"},
                            "object": {
                                "key": item["Key"],
                                "versionId": result["VersionId"],
                            },
                        }
                    }
                )
                s3.put_object(Bucket="ura-test", Key=item["Key"], Body=b"new version")
        with (
            patch.object(
                c, "settings", return_value={"account": "demo", "hmac": "test"}
            ),
            patch.object(c, "send", side_effect=["one", "two"]) as send,
        ):
            c.processor({"Records": records}, None)
            c.processor({"Records": records}, None)
            self.assertEqual(
                [x.args[2] for x in send.call_args_list],
                [b"%PDF-first", b"%PDF-second"],
            )
            for state in ("completed", "completed", "delivered"):
                body = json.dumps(
                    {
                        "event": "envelope-" + state,
                        "data": {"accountId": "demo", "envelopeId": "two"},
                    }
                )
                sig = base64.b64encode(
                    hmac.digest(b"test", body.encode(), "sha256")
                ).decode()
                self.assertEqual(
                    c.webhook(
                        {"body": body, "headers": {"x-docusign-signature-1": sig}}, None
                    )["statusCode"],
                    200,
                )
            self.assertEqual(db.get_item(Key={"id": "one"})["Item"]["status"], "sent")
            self.assertEqual(
                db.get_item(Key={"id": "two"})["Item"]["status"], "completed"
            )

    def test_provider_payload(self):
        with (
            patch("jwt.encode", return_value="jwt"),
            patch.object(
                c,
                "exchange",
                side_effect=[
                    {"access_token": "token"},
                    {
                        "accounts": [
                            {
                                "account_id": "demo",
                                "base_uri": "https://demo.docusign.net",
                            }
                        ]
                    },
                    {"envelopeId": "test"},
                ],
            ) as http,
        ):
            result = c.send(
                dict(
                    mode="demo",
                    client="id",
                    user="user",
                    account="demo",
                    private_key="mock",
                ),
                dict(name="Ana", title="Offer", email="ana@example.org"),
                b"%PDF-a",
            )
            self.assertEqual(result, "test")
            url, body, headers = http.call_args.args
            self.assertEqual(
                url, "https://demo.docusign.net/restapi/v2.1/accounts/demo/envelopes"
            )
            self.assertEqual(
                json.loads(body)["recipients"]["signers"][0]["email"], "ana@example.org"
            )
