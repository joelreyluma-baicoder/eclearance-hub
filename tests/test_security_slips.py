import json
import time

import pytest

from hub import security, slips


# ---------- passwords and tokens ----------

def test_hash_has_expected_format():
    assert security.hash_password("correct-horse").startswith("pbkdf2_sha256$")


def test_correct_password_verifies():
    stored = security.hash_password("correct-horse")
    assert security.verify_password("correct-horse", stored)


def test_wrong_password_fails():
    stored = security.hash_password("correct-horse")
    assert not security.verify_password("wrong-horse", stored)


def test_same_password_gets_different_salts():
    assert security.hash_password("same-pass") != security.hash_password("same-pass")


def test_garbage_stored_hash_is_rejected_not_crashed():
    assert not security.verify_password("x", "nonsense")


def test_token_fingerprint_is_not_the_token():
    t = security.new_token()
    fp = security.token_fingerprint(t)
    assert fp != t and len(fp) == 64


def test_tokens_are_unique():
    assert security.new_token() != security.new_token()


# ---------- signed slips ----------

def test_valid_slip_verifies():
    token, _ = slips.issue("2026-29417")
    assert slips.verify(token)["sid"] == "2026-29417"


def test_mask_id():
    assert slips.mask_id("2026-29417") == "2026-***17"


def test_altered_signature_is_rejected():
    token, _ = slips.issue("2026-29417")
    with pytest.raises(slips.SlipError, match="signature invalid"):
        slips.verify(token + "x")


def test_swapped_payload_is_rejected():
    token, _ = slips.issue("2026-29417")
    _, sig = token.split(".")
    forged = slips._b64(json.dumps({"sid": "2025-81367", "exp": int(time.time()) + 999}).encode())
    with pytest.raises(slips.SlipError, match="signature invalid"):
        slips.verify(forged + "." + sig)


def test_expired_slip_is_rejected(monkeypatch):
    monkeypatch.setattr(slips, "TTL_HOURS", -1)
    token, _ = slips.issue("2026-29417")
    with pytest.raises(slips.SlipError, match="expired"):
        slips.verify(token)


def test_malformed_slip_is_rejected():
    with pytest.raises(slips.SlipError):
        slips.verify("abc")