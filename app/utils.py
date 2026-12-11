from datetime import UTC, datetime, timedelta
import hashlib
import hmac
import secrets


def generate_code() -> str:
    return secrets.token_urlsafe(32)

def hash_code(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()

def verify_code_hash(true_hash: str, code_hash: str) -> bool:
    return hmac.compare_digest(true_hash, code_hash)

def calc_link_expiration() -> datetime:
    return datetime.now(UTC) + timedelta(minutes=5)