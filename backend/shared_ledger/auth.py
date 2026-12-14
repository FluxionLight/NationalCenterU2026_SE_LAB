"""Password verification and expiring sessions for independent user identities."""

import hashlib
import hmac
import re
import secrets
from datetime import UTC, datetime, timedelta

from shared_ledger.domain import digest, identifier, now, require, text, utf8

ITERATIONS = 310_000


def password_hash(password: str, salt: str) -> str:
    """Use a unique salt and a deliberately expensive standard password KDF."""
    return hashlib.pbkdf2_hmac(
        "sha256", utf8(password, "密码"), bytes.fromhex(salt), ITERATIONS
    ).hex()


class AuthService:
    """Register users, authenticate credentials, and revoke sessions."""

    def __init__(self, database):
        self.database = database

    def register(self, username: str, password: str, display_name: str) -> dict:
        """Create a distinct identity with validated credentials."""
        username = text(username, "用户名", 40).lower()
        require(
            bool(re.fullmatch(r"[a-z0-9_]{3,40}", username)),
            "用户名须为 3 至 40 位字母、数字或下划线",
        )
        require(isinstance(password, str) and 8 <= len(password) <= 128, "密码长度须为 8 至 128 位")
        display_name = text(display_name, "显示名称", 40)
        salt = secrets.token_hex(16)
        hashed = password_hash(password, salt)
        with self.database.transaction() as connection:
            require(
                connection.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone()
                is None,
                "用户名已存在",
                "conflict",
                409,
            )
            user_id = identifier()
            connection.execute(
                "INSERT INTO users VALUES(?,?,?,?,?,?)",
                (user_id, username, display_name, hashed, salt, now()),
            )
        return {"user_id": user_id, "username": username, "display_name": display_name}

    def login(self, username: str, password: str) -> dict:
        """Issue a fresh token without recording the plaintext password."""
        username = text(username, "用户名", 40).lower()
        require(
            isinstance(password, str) and len(password) <= 128,
            "用户名或密码错误",
            "unauthorized",
            401,
        )
        with self.database.connect() as connection:
            user = connection.execute(
                "SELECT * FROM users WHERE username=?", (username,)
            ).fetchone()
        salt = user["salt"] if user else "00" * 16
        actual = password_hash(password, salt)
        require(
            user is not None and hmac.compare_digest(user["password_hash"], actual),
            "用户名或密码错误",
            "unauthorized",
            401,
        )
        token = secrets.token_urlsafe(32)
        expires = (datetime.now(UTC) + timedelta(hours=12)).isoformat()
        with self.database.transaction() as connection:
            connection.execute("DELETE FROM sessions WHERE expires_at < ?", (now(),))
            connection.execute(
                "INSERT INTO sessions VALUES(?,?,?)", (digest(token), user["id"], expires)
            )
        return {
            "token": token,
            "user_id": user["id"],
            "username": user["username"],
            "display_name": user["display_name"],
            "expires_at": expires,
        }

    @staticmethod
    def user(connection, token: str) -> str:
        """Require an existing unexpired session for every API operation."""
        require(isinstance(token, str), "请先登录", "unauthorized", 401)
        row = connection.execute(
            "SELECT user_id FROM sessions WHERE token_hash=? AND expires_at>?",
            (digest(token), now()),
        ).fetchone()
        require(row is not None, "登录已失效，请重新登录", "unauthorized", 401)
        return row["user_id"]

    def logout(self, token: str) -> dict:
        """Revoke the presented session without affecting other windows."""
        with self.database.transaction() as connection:
            connection.execute("DELETE FROM sessions WHERE token_hash=?", (digest(token),))
        return {"logged_out": True}
