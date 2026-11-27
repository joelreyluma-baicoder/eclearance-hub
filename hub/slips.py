"""R15 / R4: signed QR clearance slip (HMAC-SHA256 with HUB_HMAC_KEY)."""
import base64
import hashlib
import hmac
import io
import json
import os
import secrets
from datetime import datetime, timedelta, timezone

import qrcode
from dotenv import load_dotenv

load_dotenv()

TTL_HOURS = 72


class SlipError(Exception):
    """The slip is not valid."""


def _key():
    key = os.environ.get("HUB_HMAC_KEY", "")
    if len(key) < 32:
        raise RuntimeError("HUB_HMAC_KEY is missing or too short in .env")
    return key.encode()


def _b64(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(body):
    return hmac.new(_key(), body.encode(), hashlib.sha256).hexdigest()


def mask_id(student_id):
    """2026-29417 -> 2026-***17"""
    return f"{student_id[:4]}-***{student_id[-2:]}"


def issue(student_id):
    """Return (token, payload) for a fully cleared student."""
    now = datetime.now(timezone.utc)
    payload = {"sid": student_id, "status": "CLEARED",
               "iat": int(now.timestamp()),
               "exp": int((now + timedelta(hours=TTL_HOURS)).timestamp()),
               "jti": secrets.token_hex(8)}
    body = _b64(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode())
    return f"{body}.{_sign(body)}", payload


def verify(token):
    """Return the payload if the signature is genuine and not expired, else raise SlipError."""
    try:
        body, sig = token.split(".")
    except ValueError:
        raise SlipError("malformed slip")
    if not hmac.compare_digest(_sign(body), sig):
        raise SlipError("signature invalid: slip was forged or altered")
    try:
        payload = json.loads(_unb64(body))
        expired = payload["exp"] <= datetime.now(timezone.utc).timestamp()
        payload["sid"]
    except (ValueError, KeyError, TypeError):
        raise SlipError("malformed slip")
    if expired:
        raise SlipError("slip has expired")
    return payload


def qr_png(token):
    buf = io.BytesIO()
    qrcode.make(token).save(buf, format="PNG")
    return buf.getvalue()