"""Upload a reviewed CSV batch or export a snapshot to a dedicated worksheet."""

import argparse
import base64
import csv
import hashlib
import json
from pathlib import Path

from .cloud import client, table
from .core import LIMIT, check_pdf, validate


def batch(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if not 1 <= len(rows) <= 100:
        raise ValueError("Expected 1–100 rows")
    uploads = {}
    for row in rows:
        person = validate(row["name"], row["email"], row["title"])
        file = (path.parent / row["file"]).resolve()
        if (
            not file.is_relative_to(path.parent.resolve())
            or file.suffix.lower() != ".pdf"
        ):
            raise ValueError("PDF must be inside batch directory")
        with file.open("rb") as stream:
            pdf = stream.read(LIMIT + 1)
        check_pdf(pdf)
        meta = base64.b64encode(
            json.dumps(person, ensure_ascii=False).encode()
        ).decode()
        key = "inbox/" + hashlib.sha256(meta.encode() + pdf).hexdigest() + ".pdf"
        if key in uploads:
            raise ValueError("Duplicate row")
        uploads[key] = dict(
            Key=key,
            Body=pdf,
            Metadata={"recipient": meta},
            ContentType="application/pdf",
            IfNoneMatch="*",
        )
    return uploads.values()


def export(sheet_id):
    import gspread

    db = table()
    fields = ["id", "title", "name", "email", "status", "updated"]
    values = [fields]
    page = db.scan()
    while True:
        values.extend([[r[f] for f in fields] for r in page["Items"] if "upload" in r])
        if "LastEvaluatedKey" not in page:
            break
        page = db.scan(ExclusiveStartKey=page["LastEvaluatedKey"])
    sheet = gspread.service_account().open_by_key(sheet_id).worksheet("Envelopes")
    sheet.update(values, range_name="A1", raw=True)
    if sheet.row_count > len(values):
        sheet.batch_clear([f"A{len(values) + 1}:F{sheet.row_count}"])


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    upload = commands.add_parser("upload")
    upload.add_argument("csv", type=Path)
    upload.add_argument("--bucket")
    commands.add_parser("export").add_argument("sheet_id")
    args = parser.parse_args()
    if args.command == "export":
        return export(args.sheet_id)
    uploads = batch(args.csv)
    print(len(uploads), "validated")
    if not args.bucket:
        return
    s3 = client("s3")
    for item in uploads:
        try:
            s3.put_object(Bucket=args.bucket, **item)
        except s3.exceptions.ClientError as error:
            if error.response["ResponseMetadata"]["HTTPStatusCode"] != 412:
                raise
            print("Already uploaded", item["Key"])
        else:
            print("Uploaded", item["Key"])


if __name__ == "__main__":
    main()
