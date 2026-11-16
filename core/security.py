"""Mã hoá mật khẩu bằng PBKDF2-SHA256 (thư viện chuẩn của Python, không cần cài thêm).

Chuỗi lưu trong database có dạng:  pbkdf2_sha256$<số vòng>$<salt hex>$<hash hex>
Không ai (kể cả người có file database) đọc ngược ra được mật khẩu gốc.
"""
import hashlib
import hmac
import secrets

ALGO = "pbkdf2_sha256"
ITERATIONS = 260_000


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), ITERATIONS).hex()
    return f"{ALGO}${ITERATIONS}${salt}${digest}"


def is_hashed(stored: str | None) -> bool:
    return bool(stored) and stored.startswith(ALGO + "$")


def verify_password(password: str, stored: str | None) -> bool:
    if not is_hashed(stored):
        return False
    try:
        _, iters, salt, digest = stored.split("$")
        test = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iters)).hex()
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(test, digest)
