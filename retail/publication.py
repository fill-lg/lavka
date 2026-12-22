"""Card transitions. All callers hold a transaction and a freshly checked revision."""

from .codec import dump
from .content import template
from .errors import Problem
from .indexing import invalid
from .quality import qa


def save(db, offer, state, card, issues):
    db.execute(
        """INSERT INTO cards(sku,state,data,issues,invalid) VALUES(?,?,?,?,?)
        ON CONFLICT(sku) DO UPDATE SET state=excluded.state,data=excluded.data,
            issues=excluded.issues,invalid=excluded.invalid""",
        (
            offer["sku"],
            state,
            dump(card),
            dump(issues),
            int(card is None or invalid(offer, card)),
        ),
    )


def transition(db, p, item, generated=None):
    action = p["action"]
    state, card, o = item["state"], item["card"], item["offer"]
    if state == "published":
        if action == "publish" and not item["blocked"]:
            return "Уже опубликовано", {"code": "already_published"}
        raise Problem("immutable", "Опубликованную карточку нельзя изменить")
    if action in ("generate", "llm") and generated:
        state, card = "draft", generated
    elif action == "edit" and card:
        candidate = p.get("card")
        if (
            not isinstance(candidate, dict)
            or not candidate
            or len(dump(candidate)) > 6000
        ):
            raise Problem(
                "edit_fields", "Нужен непустой объект карточки до 6000 символов"
            )
        reference = template(o)
        for key, value in candidate.items():
            if (
                key not in reference
                or type(value) is not type(reference[key])
                or isinstance(value, list)
                and not all(isinstance(v, str) for v in value)
            ):
                raise Problem("edit_schema", "Проверьте состав и типы полей карточки")
        state, card = "draft", candidate
    elif action == "reject" and card:
        state = "rejected"
    elif action == "check" and card:
        state = "draft" if item["blocked"] else "review"
    elif action == "approve" and state == "review" and not item["blocked"]:
        state = "approved"
    elif action == "publish" and state == "approved" and not item["blocked"]:
        state = "published"
    else:
        if item["blocked"]:
            raise Problem(
                "blocked", "Проверьте соглашение, остаток, маржу и ошибки карточки"
            )
        raise Problem("transition", "Действие недоступно на текущем этапе")
    issues = qa(o, card, item["blocks"])
    if item.get("duplicate"):
        issues.append(
            dict(field="title", level="error", message="Повтор названия и бренда")
        )
    save(db, o, state, card, issues)
    details = {}
    if any(x["level"] == "error" for x in issues) and action == "check":
        details.update(level="error", code="qa_failed")
    elif issues:
        details.update(level="warning", code="qa_notice")
    result = {
        "draft": "Черновик",
        "review": "Готово к одобрению",
        "rejected": "Отклонено",
        "approved": "Карточка одобрена",
        "published": "Опубликовано",
    }[state]
    if issues:
        result += " · " + " · ".join(f"{i['field']} — {i['message']}" for i in issues)
    return result, details
