"""R12: password hashing and session tokens (standard library only)."""
import hashlib
import hmac
import secrets

ITERATIONS = 600_000  # PBKDF2 work factor; makes password guessing slow
_DUMMY = None


def hash_password(password, iterations=ITERATIONS):
    """Return 'pbkdf2_sha256$iterations$salt$hash' with a fresh random salt."""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password, stored):
    """Constant-time check of a password against a stored hash string."""
    try:
        algo, iters, salt_hex, hash_hex = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                     bytes.fromhex(salt_hex), int(iters))
    except (ValueError, AttributeError):
        return False
    return hmac.compare_digest(digest.hex(), hash_hex)


def burn_time():
    """Spend the same time as a real check, so a wrong USERNAME can't be told from a wrong PASSWORD."""
    global _DUMMY
    if _DUMMY is None:
        _DUMMY = hash_password("not-a-real-password")
    verify_password("wrong", _DUMMY)


def new_token():
    """A random, unguessable session token (given to the client once)."""
    return secrets.token_urlsafe(32)


def token_fingerprint(token):
    """We store only a SHA-256 of the token, so a stolen database can't be used to log in."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()