"""Single-transaction edits and a two-phase path for slow model calls."""

from time import perf_counter

from .catalog import PARAMS, validate_query, snapshot, get_item
from .intake import DEMO_FILES, dump, ingest, FIX
from .errors import Problem
from .storage import ACTIONS, transaction, check_revision, revision, event
from .ranking import decide
from .content import generate, template
from .providers import model, availability, budget
from .publication import transition, save
from .quality import qa
from .refresh import preview, refresh


def validate(p):
    if not isinstance(p, dict) or p.get("action") not in ACTIONS:
        raise Problem("unknown_action", "Неизвестная команда")
    a = p["action"]
    validate_query(p)
    allowed = {"action", "sku", "revision", "budget"} | PARAMS
    specific = {
        "import": "raw",
        "edit": "card",
        "agreement": "agreement",
        "reset": "confirm",
        "refresh_demo": "confirm",
        "llm": "confirm",
    }
    if a in specific:
        allowed.add(specific[a])
    if a == "refresh_demo":
        allowed.discard("sku")
    if set(p) - allowed:
        raise Problem("unexpected_field", "Неизвестное поле команды")
    if not isinstance(p.get("sku", ""), str) or len(p.get("sku", "")) > 160:
        raise Problem("invalid_sku", "Проверьте SKU")
    b = p.get("budget")
    if b is not None and (type(b) is not int or not 0 <= b <= 99_999_999):
        raise Problem(
            "budget", "Бюджет на единицу должен быть целым числом от 0 до 99 999 999"
        )
    return a, b


def apply(db, p, a, b):
    target = ""
    details = {}
    if a == "demo":
        conflicts = 0
        for name in DEMO_FILES:
            report = ingest(db, (FIX / name).read_text(encoding="utf8"))
            conflicts += sum(entry[1] == "Конфликт" for entry in report)
        result = "Обработаны три демонстрационных прайса"
        if conflicts:
            result += (
                f" · Пропущено конфликтов — {conflicts}. Проверьте раздел «Импорт»."
            )
            details.update(code="import_issues", level="warning")
    elif a == "refresh_demo":
        target, result, details = refresh(db, p.get("confirm"))
    elif a == "reset":
        if p.get("confirm") is not True:
            raise Problem("confirmation", "Подтвердите сброс демо")
        for t in (
            "offer_history",
            "agreement_skus",
            "attempts",
            "imports",
            "cards",
            "offers",
            "suppliers",
            "events",
        ):
            db.execute("delete from " + t)
        result = "Данные демо очищены"
    elif a == "import":
        report = ingest(db, p.get("raw"))
        target = str(db.execute("SELECT last_insert_rowid()").fetchone()[0])
        counts = {
            key: sum(row[1] == key for row in report)
            for key in ("Добавлено", "Повтор", "Конфликт", "Ошибка")
        }
        if counts["Ошибка"] or counts["Конфликт"]:
            details.update(
                code="import_issues",
                level="warning" if counts["Добавлено"] else "error",
            )
        result = " · ".join(f"{key} — {n}" for key, n in counts.items())
    elif a == "agreement":
        agreement = p.get("agreement")
        if not isinstance(agreement, dict) or set(agreement) - {"skus"} != {
            "name",
            "state",
            "terms",
            "until",
            "proof",
        }:
            raise Problem("agreement_fields", "Проверьте поля соглашения")
        decide(db, **agreement)
        target = agreement["name"]
        result = dump(agreement)
    else:
        target = p.get("sku")
        if not target:
            raise Problem("missing_sku", "Укажите SKU товара")
        item = get_item(db, target, b)
        generated = None
        if a == "generate":
            start = perf_counter()
            generated = generate(item["offer"])
            db.execute(
                """INSERT INTO attempts(sku,provider,finished,revision,outcome,elapsed_ms)
                VALUES(?,'template',CURRENT_TIMESTAMP,?,'ok',?)""",
                (target, revision(db), int((perf_counter() - start) * 1000)),
            )
        result, details = transition(db, p, item, generated)
    return event(
        db,
        a,
        target,
        result,
        change=details.get("code") not in ("already_published", "already_current"),
        **details,
    )


def _response(db, p, event_id=None):
    data = dict(revision=revision(db), **snapshot(db, p))
    if p.get("view") == "overview" and data["counts"]["imported"]:
        data["demo_updates"] = preview(db)
    if p.get("view") != "store":
        calls = db.execute("SELECT calls FROM workflow").fetchone()[0]
        data["provider"] = dict(mode=availability(), remaining=max(0, budget() - calls))
    if event_id is not None:
        data["notice"] = dict(
            db.execute(
                "SELECT id,level,code,result FROM events WHERE id=?", (event_id,)
            ).fetchone()
        )
    return data


def _reserve(path, p):
    with transaction(path, write=True) as db:
        check_revision(db, p.get("revision"))
        sku = p.get("sku", "")
        item = get_item(db, sku)
        if item["state"] == "published":
            raise Problem("immutable", "Опубликованную карточку нельзя изменить")
        o = item["offer"]
        if any(i["level"] == "error" for i in qa(o, template(o), [])):
            raise Problem(
                "unsafe_input",
                "Устраните ошибки исходных данных до обращения к модели",
                422,
            )
        db.execute("""UPDATE attempts SET finished=CURRENT_TIMESTAMP,outcome='interrupted'
            WHERE outcome='running' AND started<datetime('now','-2 minutes')""")
        if db.execute(
            """SELECT 1 FROM attempts WHERE sku=? AND revision=? AND outcome='running'""",
            (sku, p["revision"]),
        ).fetchone():
            raise Problem("in_progress", "Эта карточка уже генерируется", 409)
        if not db.execute(
            "UPDATE workflow SET calls=calls+1 WHERE calls<?", (budget(),)
        ).rowcount:
            raise Problem("quota", "Лимит запросов LLM исчерпан", 429)
        attempt = db.execute(
            "INSERT INTO attempts(sku,provider,revision) VALUES(?,?,?)",
            (sku, availability(), p["revision"]),
        ).lastrowid
        event(db, "llm", sku, f"Запрос к модели №{attempt}", code="started")
        return o, attempt


def _llm(path, p):
    # Hold no SQLite locks during network I/O. Failed attempts also consume the budget.
    offer, attempt = _reserve(path, p)
    start = perf_counter()
    response = problem = card = None
    try:
        response = model(offer)
        card = generate(offer, lambda _: response.content)
    except Problem as exc:
        problem = exc
    except TimeoutError:
        problem = Problem("provider_timeout", "Модель не ответила вовремя", 504)
    except (OSError, ValueError, TypeError, AttributeError):
        problem = Problem(
            "provider_response", "Проверьте доступность и ответ модели", 502
        )
    elapsed = round((perf_counter() - start) * 1000)
    with transaction(path, write=True) as db:
        sku = offer["sku"]
        if p["revision"] != revision(db):
            problem = Problem(
                "stale_revision",
                "При генерации данные изменились. Ответ не применён.",
                409,
            )
        updated = db.execute(
            """UPDATE attempts SET outcome=?,finished=CURRENT_TIMESTAMP,
                    elapsed_ms=?,prompt_tokens=?,completion_tokens=? WHERE id=? AND outcome='running'""",
            (
                problem.code if problem else "ok",
                elapsed,
                getattr(response, "prompt_tokens", None),
                getattr(response, "completion_tokens", None),
                attempt,
            ),
        )
        if not updated.rowcount:
            raise Problem("stale_revision", "Попытка отменена. Ответ не применён.", 409)
        if problem:
            # Do not destroy a previous good draft or overwrite another operator's work.
            change = problem.status != 409 and get_item(db, sku)["state"] == "new"
            if change:
                save(db, offer, "error", None, [])
            event_id = event(
                db,
                "llm",
                sku,
                str(problem),
                code=problem.code,
                level="error",
                status=problem.status,
                change=change,
            )
            return dict(
                _response(db, p, event_id),
                **problem.body(),
                status=problem.status,
                event_id=event_id,
            )
        result, details = transition(db, p, get_item(db, sku), card)
        event_id = event(
            db, "llm", sku, f"{result} · {elapsed} мс", change=True, **details
        )
        return _response(db, p, event_id)


def run(path, p):
    a, b = validate(p)
    if a == "llm":
        if availability() != "off" and p.get("confirm") is not True:
            raise Problem("confirmation", "Подтвердите обращение к модели")
        return _llm(path, p)
    with transaction(path, write=a != "read") as db:
        event_id = None
        if a != "read":
            check_revision(db, p.get("revision"))
            event_id = apply(db, p, a, b)
        return _response(db, p, event_id)
