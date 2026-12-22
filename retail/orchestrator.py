from .catalog import PARAMS, validate_query, snapshot, get_item
from .indexing import invalid
from .intake import dump, ingest, FIX
from .errors import Problem
from .storage import ACTIONS, transaction, check_revision, revision, event
from .ranking import decide
from .content import generate, model, qa


def transition(db, p, item):
    a = p["action"]
    state, card, o = item["state"], item["card"], item["offer"]
    if state == "published":
        if a == "publish" and not item["blocked"]:
            return "Уже опубликовано", {"code": "already_published"}
        raise Problem("immutable", "Опубликованную карточку нельзя изменить")
    if a in ("generate", "llm"):
        if a == "llm" and db.execute("select calls from workflow").fetchone()[0] >= 5:
            raise Problem("quota", "Лимит запросов LLM исчерпан", 429)
        if a == "llm":
            db.execute("UPDATE workflow SET calls=calls+1")
        try:
            card = generate(o, model if a == "llm" else None)
        except Exception:
            state, card = "error", None
        else:
            state = "draft"
    elif (
        a == "edit"
        and card
        and isinstance(p["card"], dict)
        and p["card"]
        and len(dump(p["card"])) < 6000
    ):
        state, card = "draft", p["card"]
    elif a == "reject" and card:
        state = "rejected"
    elif a == "check" and card:
        state = "review"
    elif a == "approve" and state == "review" and not item["blocked"]:
        state = "approved"
    elif a == "publish" and state == "approved" and not item["blocked"]:
        state = "published"
    else:
        if item["blocked"]:
            raise Problem(
                "blocked", "Проверьте соглашение, остаток, маржу и ошибки карточки"
            )
        raise Problem("transition", "Действие недоступно на текущем этапе")
    issues = qa(o, card, item["blocks"]) if card is not None else []
    if state == "review" and any(x["level"] == "error" for x in issues):
        state = "draft"
    db.execute(
        "REPLACE INTO cards(sku,state,data,issues,invalid) VALUES(?,?,?,?,?)",
        (
            o["sku"],
            state,
            dump(card),
            dump(issues),
            int(card is None or invalid(o, card)),
        ),
    )
    details = {}
    if state == "error":
        details.update(level="error", code="provider_error")
    elif any(x["level"] == "error" for x in issues) and a == "check":
        details.update(level="error", code="qa_failed")
    elif issues:
        details.update(level="warning", code="qa_notice")
    result = state + (" · сбой провайдера" if state == "error" else " " + dump(issues))
    return result, details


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
    }
    if a in specific:
        allowed.add(specific[a])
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
        for name in ("0.csv", "1.csv", "home.json"):
            ingest(db, (FIX / name).read_text(encoding="utf8"))
        result = "Обработаны три демонстрационных прайса"
    elif a == "reset":
        if p.get("confirm") is not True:
            raise Problem("confirmation", "Подтвердите сброс демо")
        for t in ("imports", "cards", "offers", "suppliers", "events"):
            db.execute("delete from " + t)
        result = "Данные демо очищены"
    elif a == "import":
        report = ingest(db, p.get("raw"))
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
        if not isinstance(agreement, dict) or set(agreement) != {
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
        result, details = transition(db, p, get_item(db, target, b))
    event(
        db,
        a,
        target,
        result,
        change=details.get("code") != "already_published",
        **details,
    )


def run(path, p):
    a, b = validate(p)
    with transaction(path, write=a != "read") as db:
        if a != "read":
            check_revision(db, p.get("revision"))
            apply(db, p, a, b)
        return dict(revision=revision(db), **snapshot(db, p))
