import json
from .intake import dump, ingest, FIX
from .errors import Problem
from .storage import ACTIONS, transaction, check_revision, revision, event
from .ranking import decide, rank
from .content import generate, model, qa


def snapshot(db, budget):
    suppliers = {r["name"]: dict(r) for r in db.execute("select * from suppliers")}
    items = []
    for r in db.execute(
        "select o.data as offer,c.* from offers o left join cards c using(sku) order by o.sku"
    ):
        o = json.loads(r["offer"])
        card = json.loads(r["data"]) if r["data"] else None
        score = rank(o, suppliers[o["supplier"]], budget)
        issues = qa(o, card, score["blocks"]) if card else []
        items.append(
            dict(
                offer=o,
                card=card,
                state=r["state"] or "new",
                issues=issues,
                blocked=bool(score["blocks"])
                or any(i["level"] == "error" for i in issues),
                **score,
            )
        )
    seen = set()
    for item in items:
        o = item["offer"]
        key = (o["name"].casefold(), o["brand"].casefold())
        if key in seen:
            item["blocked"] = True
            item["issues"].append(
                dict(field="title", level="error", message="Повтор названия и бренда")
            )
        seen.add(key)
    return dict(
        items=sorted(items, key=lambda i: -i["score"]),
        suppliers=list(suppliers.values()),
        imports=[
            dict(r)
            for r in db.execute("select * from imports order by rowid desc limit 10")
        ],
        events=[
            dict(r)
            for r in db.execute("select * from events order by id desc limit 200")
        ],
    )


def transition(db, p, items):
    a = p["action"]
    item = next((i for i in items if i["offer"]["sku"] == p["sku"]), None)
    if not item:
        raise Problem("unknown_sku", "Такого SKU нет в прайсе")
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
        "replace into cards values(?,?,?,?)",
        (o["sku"], state, dump(card), dump(issues)),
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
    allowed = {"action", "sku", "revision", "budget"}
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
        result, details = transition(db, p, snapshot(db, b)["items"])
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
        return dict(revision=revision(db), **snapshot(db, b))
