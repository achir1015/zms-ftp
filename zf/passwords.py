"""密碼雜湊（PBKDF2-SHA256，加鹽）。"""
import hashlib
import hmac
import os

ROUNDS = 240_000


def make(pw: str, rounds: int = ROUNDS) -> str:
    """FTP 帳號用較少回合（每次登入都要驗證、批次建立 45 個帳號也不會等太久）。"""
    salt = os.urandom(16)
    k = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, rounds)
    return "pbkdf2_sha256$%d$%s$%s" % (rounds, salt.hex(), k.hex())


def verify(pw: str, stored: str) -> bool:
    try:
        _, rounds, salt, k = stored.split("$")
        got = hashlib.pbkdf2_hmac("sha256", (pw or "").encode("utf-8"), bytes.fromhex(salt), int(rounds))
        return hmac.compare_digest(got.hex(), k)
    except Exception:
        return False
