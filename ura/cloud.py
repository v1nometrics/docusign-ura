"""AWS entry points. Never log the request body, signer, or provider responses."""

import base64
import hashlib
import hmac
import json
import os
import re
import time
from urllib import parse, request

from .core import LIMIT, advance, check_pdf, now, validate


def client(service):
    import boto3

    return boto3.client(service)


def table():
    import boto3

    return boto3.resource("dynamodb").Table(os.environ["TABLE"])


def settings():
    return json.loads(
        client("secretsmanager").get_secret_value(SecretId=os.environ["SECRET"])[
            "SecretString"
        ]
    )


def exchange(url, data, headers):
    with request.urlopen(request.Request(url, data, headers), timeout=15) as result:
        return json.load(result)


def send(config, person, pdf):
    import jwt

    host = {"demo": "account-d.docusign.com", "live": "account.docusign.com"}[
        config["mode"]
    ]
    issued = int(time.time())
    assertion = jwt.encode(
        dict(
            iss=config["client"],
            sub=config["user"],
            aud=host,
            iat=issued,
            exp=issued + 600,
            scope="signature impersonation",
        ),
        config["private_key"],
        algorithm="RS256",
    )
    token = exchange(
        f"https://{host}/oauth/token",
        parse.urlencode(
            dict(
                grant_type="urn:ietf:params:oauth:grant-type:jwt-bearer",
                assertion=assertion,
            )
        ).encode(),
        {},
    )["access_token"]
    auth = {"Authorization": "Bearer " + token}
    accounts = exchange(f"https://{host}/oauth/userinfo", None, auth)["accounts"]
    account = next(a for a in accounts if a["account_id"] == config["account"])
    base = account["base_uri"]
    if not re.fullmatch(r"https://[a-zA-Z0-9-]+\.docusign\.net", base):
        raise ValueError("Unexpected API host")
    signer = dict(
        name=person["name"],
        email=person["email"],
        recipientId="1",
        tabs={
            "signHereTabs": [
                dict(anchorString="/sn1/", anchorIgnoreIfNotPresent="false")
            ]
        },
    )
    payload = dict(
        emailSubject=person["title"],
        status="sent",
        recipients=dict(signers=[signer]),
        documents=[
            dict(
                documentId="1",
                name="Contract.pdf",
                fileExtension="pdf",
                documentBase64=base64.b64encode(pdf).decode(),
            )
        ],
    )
    return exchange(
        f"{base}/restapi/v2.1/accounts/{config['account']}/envelopes",
        json.dumps(payload).encode(),
        {**auth, "Content-Type": "application/json"},
    )["envelopeId"]


def process(record):
    s3 = record["s3"]
    bucket = s3["bucket"]["name"]
    obj = s3["object"]
    key = parse.unquote_plus(obj["key"])
    version = obj["versionId"]
    if (
        bucket != os.environ["BUCKET"]
        or not key.startswith("inbox/")
        or not key.endswith(".pdf")
        or not version
        or version == "null"
    ):
        raise ValueError("Invalid source")
    source = client("s3").get_object(Bucket=bucket, Key=key, VersionId=version)
    if source["ContentLength"] > LIMIT or "recipient" not in source["Metadata"]:
        raise ValueError("Invalid upload")
    person = validate(
        **json.loads(base64.b64decode(source["Metadata"]["recipient"], validate=True))
    )
    pdf = source["Body"].read(LIMIT + 1)
    check_pdf(pdf)
    db = table()
    lock = (
        "upload#"
        + hashlib.sha256(json.dumps([bucket, key, version]).encode()).hexdigest()
    )
    try:
        db.put_item(
            Item=dict(
                id=lock, status="pending", updated=now(), source=key, version=version
            ),
            ConditionExpression="attribute_not_exists(id)",
        )
    except db.meta.client.exceptions.ConditionalCheckFailedException:
        if (
            db.get_item(Key={"id": lock}, ConsistentRead=True)["Item"]["status"]
            == "processed"
        ):
            return
        raise RuntimeError("Reconcile pending upload before retry")
    # Once submission starts, a timeout is ambiguous. Never resend automatically.
    envelope = send(settings(), person, pdf)
    db.put_item(
        Item=dict(id=envelope, status="sent", updated=now(), upload=lock, **person),
        ConditionExpression="attribute_not_exists(id)",
    )
    db.update_item(
        Key={"id": lock},
        UpdateExpression="SET #s=:done, envelope=:e",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":done": "processed", ":e": envelope},
    )


def processor(event, context):
    failures = 0
    for record in event["Records"]:
        try:
            process(record)
        except Exception as exc:
            print("Upload failed:", type(exc).__name__)
            failures += 1
    if failures:
        raise RuntimeError(f"{failures} upload(s) require attention")


def update(envelope, status):
    db = table()
    row = db.get_item(Key={"id": envelope}, ConsistentRead=True).get("Item")
    if not row:
        raise LookupError("Unknown envelope")
    if advance(row["status"], status):
        db.update_item(
            Key={"id": envelope},
            ConditionExpression="#s=:old",
            UpdateExpression="SET #s=:new, updated=:t",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={
                ":old": row["status"],
                ":new": status,
                ":t": now(),
            },
        )


def webhook(event, context):
    def reply(code):
        return {"statusCode": code, "body": ""}

    try:
        body = event["body"]
        raw = (
            base64.b64decode(body, validate=True)
            if event.get("isBase64Encoded")
            else body.encode()
        )
        config = settings()
        if not config["hmac"]:
            return reply(503)
        digest = base64.b64encode(hmac.digest(config["hmac"].encode(), raw, "sha256"))
        if not any(
            re.fullmatch(r"x-docusign-signature-\d+", k.lower())
            and hmac.compare_digest(v.encode(), digest)
            for k, v in event["headers"].items()
        ):
            return reply(401)
        payload = json.loads(raw)
        data = payload["data"]
        if data["accountId"] != config["account"]:
            return reply(403)
        kind = payload["event"]
        if kind not in (
            "envelope-completed",
            "envelope-delivered",
            "envelope-declined",
            "envelope-voided",
        ):
            return reply(204)
        envelope = data["envelopeId"]
        if not re.fullmatch("[a-zA-Z0-9-]{1,64}", envelope):
            return reply(400)
    except (KeyError, ValueError, TypeError, AttributeError):
        return reply(400)
    try:
        update(envelope, kind.split("-")[1])
    except Exception:
        return reply(503)
    return reply(200)
