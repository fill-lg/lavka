"""Derived values used by SQLite, computed once per offer version."""

from collections import Counter
from unicodedata import normalize

from .codec import dump
from .content import template
from .quality import qa
from .ranking import rank


def fold(text):
    return normalize("NFC", text).casefold()


def totals(report):
    counts = Counter(row[1] for row in report)
    return tuple(counts[k] for k in ("Добавлено", "Повтор", "Конфликт", "Ошибка"))


def invalid(offer, card):
    return any(i["level"] == "error" for i in qa(offer, card, []))


def columns(db, offer, *, duplicate=None):
    key = dump([fold(" ".join(offer[k].split())) for k in ("brand", "name")])
    if duplicate is None:
        duplicate = (
            db.execute(
                "SELECT 1 FROM offers WHERE identity_key=? AND sku<>? LIMIT 1",
                (key, offer["sku"]),
            ).fetchone()
            is not None
        )
    score = rank(offer, {"state": "new"})
    blocked = (
        duplicate
        or invalid(offer, template(offer))
        or any(k != "supplier" for k in score["blocks"])
    )
    text = fold("\n".join(str(v) for v in offer.values()))
    return (
        offer["supplier"],
        key,
        text,
        offer["cost"],
        score["score"],
        int(blocked),
        int(duplicate),
    )
