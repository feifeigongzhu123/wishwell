# -*- coding: utf-8 -*-
"""WishWell 安全与加密工具。

- AES-GCM 加密愿望内容（密钥不写进仓库）
- 可选密码 PBKDF2 哈希
- 随机会话令牌（数据库只存哈希）
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT = Path(__file__).resolve().parent.parent

SESSION_DAYS = 180
PBKDF2_ITERATIONS = 210_000

_key_cache: bytes | None = None
_admin_token_cache: str | None = None


def data_dir() -> Path:
    p = Path(os.environ.get("WISHWELL_DATA", str(ROOT / "data")))
    p.mkdir(parents=True, exist_ok=True)
    return p


def _b64decode(value: str) -> bytes:
    value = (value or "").strip()
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii")


def load_key() -> bytes:
    """优先 WISHWELL_SECRET（base64 的 32 字节），否则 data/secret.key。"""
    global _key_cache
    if _key_cache is not None:
        return _key_cache

    env = os.environ.get("WISHWELL_SECRET")
    if env:
        raw = _b64decode(env)
        if len(raw) != 32:
            raise RuntimeError("WISHWELL_SECRET 必须是 base64 编码的 32 字节密钥")
        _key_cache = raw
        return raw

    path = data_dir() / "secret.key"
    if path.exists():
        raw = _b64decode(path.read_text(encoding="utf-8"))
        if len(raw) != 32:
            raise RuntimeError("data/secret.key 格式损坏：需要 base64 编码的 32 字节密钥")
        _key_cache = raw
        return raw

    raw = secrets.token_bytes(32)
    path.write_text(_b64encode(raw), encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    _key_cache = raw
    return raw


class Vault:
    def __init__(self, key: bytes | None = None):
        self.aead = AESGCM(key or load_key())

    def encrypt_obj(self, obj: dict, aad: str) -> str:
        nonce = secrets.token_bytes(12)
        plain = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        cipher = self.aead.encrypt(nonce, plain, aad.encode("utf-8"))
        return _b64encode(nonce + cipher)

    def decrypt_obj(self, token: str, aad: str) -> dict:
        raw = _b64decode(token)
        if len(raw) < 13:
            raise ValueError("密文长度异常")
        nonce, cipher = raw[:12], raw[12:]
        plain = self.aead.decrypt(nonce, cipher, aad.encode("utf-8"))
        return json.loads(plain.decode("utf-8"))



def hash_secret(value: str) -> tuple[str, str]:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", value.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return _b64encode(salt), _b64encode(digest)


def verify_secret(value: str, salt_b64: str, hash_b64: str) -> bool:
    try:
        salt = _b64decode(salt_b64)
        expected = _b64decode(hash_b64)
        digest = hashlib.pbkdf2_hmac("sha256", value.encode("utf-8"), salt, PBKDF2_ITERATIONS)
        return hmac.compare_digest(digest, expected)
    except Exception:
        return False


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def admin_token() -> str:
    """优先 WISHWELL_ADMIN_TOKEN，否则 data/admin-token.txt（首次自动生成）。"""
    global _admin_token_cache
    if _admin_token_cache:
        return _admin_token_cache

    env = os.environ.get("WISHWELL_ADMIN_TOKEN")
    if env:
        _admin_token_cache = env.strip()
        return _admin_token_cache

    path = data_dir() / "admin-token.txt"
    if path.exists():
        token = path.read_text(encoding="utf-8").strip()
    else:
        token = secrets.token_urlsafe(24)
        path.write_text(token, encoding="utf-8")
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    _admin_token_cache = token
    return token
