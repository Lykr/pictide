"""Local page access password storage, scrypt verification, and HMAC sessions."""
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import secrets
import tempfile
import threading
import time

from ..domain import ValidationError

MAX_PASSWORD_LENGTH = 128
MAX_FAILED_ATTEMPTS = 5
COOLDOWN_SECONDS = 30
SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32


class AccessLockRateLimitError(Exception):
    def __init__(self, retry_after: int):
        self.retry_after = max(1, int(retry_after))
        super().__init__(f"密码尝试次数过多，请 {self.retry_after} 秒后再试。")


def _validate_password(password, *, label="密码"):
    if not isinstance(password, str) or not password.strip():
        raise ValidationError(f"请输入{label}。")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise ValidationError(f"{label}长度不能超过 {MAX_PASSWORD_LENGTH} 个字符。")
    return password


def _hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )


def _sign_token(secret_bytes: bytes) -> str:
    nonce = secrets.token_hex(16)
    payload = f"v1.{nonce}"
    sig = hmac.new(secret_bytes, payload.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def _verify_token(secret_bytes: bytes, token: str | None) -> bool:
    if not isinstance(token, str) or not token:
        return False
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != "v1" or not parts[1] or not parts[2]:
        return False
    payload = f"{parts[0]}.{parts[1]}"
    expected = hmac.new(secret_bytes, payload.encode("ascii"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, parts[2])


class AccessLockStore:
    """Stores scrypt password hash and session signing key outside pictide.sqlite3."""

    def __init__(self, root):
        self.root = Path(root) / "credentials"
        self.path = self.root / "access_lock.json"
        self._lock = threading.RLock()
        self._failures: dict[str, tuple[int, float]] = {}

    def _read(self) -> dict | None:
        if not self.path.exists():
            return None
        try:
            raw = self.path.read_text(encoding="utf-8")
            doc = json.loads(raw)
        except (OSError, ValueError) as exc:
            raise ValidationError("访问密码配置读取失败，可使用 --reset-password 重置。") from exc
        if (not isinstance(doc, dict)
                or not isinstance(doc.get("salt"), str)
                or not isinstance(doc.get("hash"), str)
                or not isinstance(doc.get("session_secret"), str)):
            raise ValidationError("访问密码配置格式无效，可使用 --reset-password 重置。")
        return doc

    def _write(self, doc: dict) -> None:
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.name != "nt":
            self.root.chmod(0o700)
        raw = (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        fd, temporary = tempfile.mkstemp(dir=self.root, prefix="access_lock.", suffix=".tmp")
        try:
            if os.name != "nt":
                os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    @property
    def enabled(self) -> bool:
        with self._lock:
            return self.path.exists()

    def status(self, token: str | None = None) -> dict:
        with self._lock:
            doc = self._read()
            if doc is None:
                return {"enabled": False, "authenticated": True}
            secret_bytes = bytes.fromhex(doc["session_secret"])
            return {"enabled": True, "authenticated": _verify_token(secret_bytes, token)}

    def verify_session(self, token: str | None) -> bool:
        with self._lock:
            doc = self._read()
            if doc is None:
                return True
            secret_bytes = bytes.fromhex(doc["session_secret"])
            return _verify_token(secret_bytes, token)

    def _check_password(self, doc: dict, password: str) -> bool:
        salt = bytes.fromhex(doc["salt"])
        expected = bytes.fromhex(doc["hash"])
        actual = _hash_password(password, salt)
        return hmac.compare_digest(expected, actual)

    def unlock(self, password: str, client_key: str = "local") -> str:
        with self._lock:
            doc = self._read()
            if doc is None:
                return ""
            now = time.monotonic()
            count, blocked_until = self._failures.get(client_key, (0, 0.0))
            if blocked_until > now:
                raise AccessLockRateLimitError(math.ceil(blocked_until - now))
            if blocked_until and blocked_until <= now:
                count = 0
            if not isinstance(password, str) or not password or len(password) > MAX_PASSWORD_LENGTH:
                matched = False
            else:
                matched = self._check_password(doc, password)
            if not matched:
                count += 1
                if count >= MAX_FAILED_ATTEMPTS:
                    self._failures[client_key] = (count, now + COOLDOWN_SECONDS)
                    raise AccessLockRateLimitError(COOLDOWN_SECONDS)
                self._failures[client_key] = (count, 0.0)
                raise ValidationError("密码错误。")
            self._failures.pop(client_key, None)
            secret_bytes = bytes.fromhex(doc["session_secret"])
            return _sign_token(secret_bytes)

    def set_password(self, new_password: str, current_password: str | None = None) -> str:
        _validate_password(new_password, label="新密码")
        with self._lock:
            existing = self._read()
            if existing is not None:
                if not isinstance(current_password, str) or not current_password:
                    raise ValidationError("请输入当前密码。")
                if len(current_password) > MAX_PASSWORD_LENGTH or not self._check_password(existing, current_password):
                    raise ValidationError("当前密码错误。")
            salt = secrets.token_bytes(16)
            digest = _hash_password(new_password, salt)
            secret_bytes = secrets.token_bytes(32)
            self._write({
                "version": 1,
                "salt": salt.hex(),
                "hash": digest.hex(),
                "session_secret": secret_bytes.hex(),
            })
            self._failures.clear()
            return _sign_token(secret_bytes)

    def disable(self, current_password: str) -> None:
        with self._lock:
            existing = self._read()
            if existing is None:
                return
            if not isinstance(current_password, str) or not current_password:
                raise ValidationError("请输入当前密码。")
            if len(current_password) > MAX_PASSWORD_LENGTH or not self._check_password(existing, current_password):
                raise ValidationError("当前密码错误。")
            self.path.unlink(missing_ok=True)
            self._failures.clear()

    def revoke_all(self) -> bool:
        with self._lock:
            existing = self._read()
            if existing is None:
                return False
            existing["session_secret"] = secrets.token_bytes(32).hex()
            self._write(existing)
            return True

    def reset(self) -> bool:
        with self._lock:
            existed = self.path.exists()
            self.path.unlink(missing_ok=True)
            self._failures.clear()
            return existed
