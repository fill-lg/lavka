"""Optional local operator sessions. Tokens live in memory, never in URLs or SQLite."""

from collections import deque
from secrets import compare_digest, token_urlsafe
from threading import Lock
from time import monotonic

from .errors import Problem


class Access:
    lifetime = 30 * 60

    def __init__(self, password=None):
        self.protected = password is not None
        self._password = (password or "").encode()
        self._tokens = {}
        self._failures = deque()
        self._lock = Lock()

    def login(self, password):
        if not self.protected or not self._password:
            raise Problem("login_disabled", "Проверьте настройку пароля сервера", 403)
        if not isinstance(password, str) or len(password) > 512:
            raise Problem("password_format", "Проверьте формат пароля")
        with self._lock:
            now = monotonic()
            while self._failures and self._failures[0] <= now - 60:
                self._failures.popleft()
            if len(self._failures) >= 5:
                raise Problem(
                    "login_limit", "Слишком много попыток. Подождите минуту.", 429
                )
            if not compare_digest(self._password, password.encode()):
                self._failures.append(now)
                raise Problem("login_failed", "Пароль не подходит", 401)
            self._failures.clear()
            token = token_urlsafe(32)
            if len(self._tokens) >= 32:
                del self._tokens[min(self._tokens, key=self._tokens.get)]
            self._tokens[token] = now + self.lifetime
            return token

    def require(self, headers, *, logout=False):
        if not self.protected:
            return
        value = headers.get("Authorization", "")
        token = value[7:] if value.startswith("Bearer ") else ""
        with self._lock:
            now = monotonic()
            if self._tokens.get(token, 0) <= now:
                self._tokens.pop(token, None)
                raise Problem("login_required", "Войдите в панель управления", 401)
            if logout:
                del self._tokens[token]
            else:
                self._tokens[token] = now + self.lifetime
