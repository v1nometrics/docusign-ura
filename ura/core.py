import re
from datetime import UTC, datetime

LIMIT = 5 * 1024 * 1024
NEXT = {
    "sent": ("delivered", "completed", "declined", "voided"),
    "delivered": ("completed", "declined", "voided"),
}


def advance(current, target):
    return target in NEXT.get(current, ())


def now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def validate(name, email, title):
    for value in (name, email, title):
        if (
            not isinstance(value, str)
            or not value.strip()
            or not value.isprintable()
            or len(value) > 100
            or value != value.strip()
        ):
            raise ValueError(
                "Use 1–100 printable characters per field, without outer spaces."
            )
    if (
        not re.fullmatch(r"[a-zA-Z0-9_+.%'-]+@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+", email)
        or ".." in email
    ):
        raise ValueError("Enter a valid email address.")
    return dict(name=name, email=email, title=title)


def check_pdf(data):
    if not data.startswith(b"%PDF-") or len(data) > LIMIT:
        raise ValueError("Expected a PDF up to 5 MiB.")
