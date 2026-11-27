"""R14: verify a drop-folder file against its HMAC-signed manifest."""
import hashlib
import hmac
import json
import os

from dotenv import load_dotenv

load_dotenv()

REQUIRED = {"file", "source", "sha256", "record_count", "created_at", "nonce", "signature"}


class ManifestError(Exception):
    """The file must NOT be imported."""


def verify_file(path, key=None):
    """Return the manifest dict if the file is genuine; raise ManifestError if not."""
    key = (key or os.environ.get("MANIFEST_HMAC_KEY", "")).encode()
    if not key:
        raise ManifestError("MANIFEST_HMAC_KEY is not set in .env")

    try:
        with open(path + ".manifest.json", encoding="utf-8") as f:
            m = json.load(f)
    except FileNotFoundError:
        raise ManifestError(f"no manifest found for {os.path.basename(path)}")
    except json.JSONDecodeError:
        raise ManifestError("manifest is not valid JSON")

    missing = REQUIRED - set(m)
    if missing:
        raise ManifestError(f"manifest is missing fields: {sorted(missing)}")

    # 1. Is the manifest itself authentic?
    body = json.dumps({k: v for k, v in m.items() if k != "signature"},
                      sort_keys=True, separators=(",", ":")).encode()
    expected = hmac.new(key, body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, str(m["signature"])):
        raise ManifestError("manifest signature invalid")

    # 2. Is it the manifest for THIS file?
    if m["file"] != os.path.basename(path):
        raise ManifestError("manifest belongs to a different file")

    # 3. Was the file changed after signing?
    with open(path, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    if not hmac.compare_digest(digest, m["sha256"]):
        raise ManifestError("file altered after signing (hash mismatch)")

    return m


if __name__ == "__main__":
    tests = [
        "starter_kit/drop_folder/accounting_balances_2026-11-20.csv",
        "starter_kit/drop_folder/library_export_2026-11-20.xml",
        "starter_kit/tamper_tests/accounting_balances_2026-11-20.csv",
    ]
    for t in tests:
        try:
            m = verify_file(t)
            print(f"OK       {t} ({m['record_count']} records)")
        except ManifestError as e:
            print(f"REJECTED {t}: {e}")