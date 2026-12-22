"""HTTP boundary for the retail workflow. Keep the original /api contract intact."""

import csv
import sqlite3

from .codec import loads
from .errors import Problem
from .orchestrator import run
from .providers import endpoint
from .storage import event, record_failure, transaction

MAX_BODY = 600_000
WORKFLOW = "/api/retail/workflow"
SESSION = "/api/retail/session"


def check_origin(handler):
    port = handler.server.server_port
    host = handler.headers.get("Host", "")
    valid = {f"127.0.0.1:{port}", f"localhost:{port}"}
    if port == 80:
        valid.update(("localhost", "127.0.0.1"))
    if (
        len(handler.headers.get_all("Host", [])) != 1
        or host not in valid
        or len(handler.headers.get_all("Origin", [])) > 1
        or handler.headers.get("Origin", f"http://{host}") != f"http://{host}"
        or handler.headers.get("Sec-Fetch-Site", "same-origin")
        not in ("same-origin", "none")
    ):
        raise Problem(
            "origin", "Запрос разрешён только с локальной страницы Лавки", 403
        )


def read_json(handler, limit=MAX_BODY):
    headers = handler.headers
    if (
        headers.get("Transfer-Encoding")
        or len(headers.get_all("Content-Length", [])) != 1
    ):
        raise Problem("length", "Укажите один Content-Length", 411)
    length = headers["Content-Length"]
    if (
        not length.isascii()
        or not length.isdigit()
        or len(length) > 10
        or not int(length)
    ):
        raise Problem("length", "Некорректная длина запроса")
    if int(length) > limit:
        raise Problem("body_limit", "Превышен лимит размера запроса", 413)
    if (
        headers.get_content_type() != "application/json"
        or len(headers.get_all("Content-Type", [])) != 1
    ):
        raise Problem("media_type", "Ожидается application/json", 415)
    handler.connection.settimeout(10)
    try:
        raw = handler.rfile.read(int(length))
        if len(raw) != int(length):
            raise ValueError()
        data = loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError()
        return data
    except (ValueError, RecursionError):
        raise Problem(
            "bad_json", "Ожидается объект JSON в UTF-8 без повторов ключей"
        ) from None
    except TimeoutError:
        raise Problem("request_timeout", "Истекло время чтения запроса", 408) from None


def session(handler, path):
    data = read_json(handler, 4096)
    access = handler.server.access
    if data == {"action": "logout"}:
        access.require(handler.headers, logout=True)
        result = {"ok": True}
        message = "Выход из панели"
    elif set(data) == {"action", "password"} and data["action"] == "login":
        result = {"token": access.login(data["password"])}
        message = "Вход в панель"
    else:
        raise Problem("session_request", "Проверьте запрос входа")
    with transaction(path, write=True) as db:
        event(db, "session", "", message)
    return result


def handle(handler, path):
    command = None
    try:
        check_origin(handler)
        if handler.path not in (WORKFLOW, SESSION):
            raise Problem("route", "Неизвестный маршрут панели", 404)
        if handler.command != "POST":
            raise Problem("method", "Используйте POST", 405)
        if handler.path == SESSION:
            response = session(handler, path)
        else:
            handler.server.access.require(handler.headers)
            command = read_json(handler)
            if command.get("action") == "llm":
                if command.get("confirm") is not True:
                    raise Problem("confirmation", "Подтвердите обращение к модели")
                endpoint()
            response = run(path, command)
            response["protected"] = handler.server.access.protected
    except Problem as exc:
        problem = exc
    except (csv.Error, ValueError, KeyError, TypeError, RecursionError, OverflowError):
        problem = Problem("invalid", "Проверьте параметры команды и формат данных")
    except sqlite3.Error:
        problem = Problem(
            "database", "База временно недоступна. Повторите запрос.", 503
        )
    else:
        return handler.send(response, status=response.get("status", 200))
    event_id = record_failure(path, problem, command)
    return handler.send(dict(problem.body(), event_id=event_id), status=problem.status)
