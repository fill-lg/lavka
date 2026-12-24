from datetime import date
from .errors import Problem


def decide(db, name, state, terms, until, proof, skus=None):
    if not isinstance(name, str) or not name.strip() or len(name) > 160:
        raise Problem("supplier", "Проверьте поставщика")
    if state not in ("draft", "pending", "approved", "rejected", "expired"):
        raise Problem("agreement", "Статус")
    if not all(
        isinstance(x, str) and x.strip() and len(x) <= 300
        for x in (terms, until, proof)
    ):
        raise Problem("agreement", "Условия, срок и основание обязательны")
    if terms == "Выбранные SKU":
        if (
            not isinstance(skus, list)
            or not 1 <= len(skus) <= 100
            or not all(isinstance(s, str) and 0 < len(s) <= 160 for s in skus)
            or len(skus) != len(set(skus))
        ):
            raise Problem("scope", "Укажите от 1 до 100 уникальных SKU")
        params = ",".join("?" for _ in skus)
        count = db.execute(
            "SELECT COUNT(*) FROM offers WHERE supplier=? AND sku IN (" + params + ")",
            (name, *skus),
        ).fetchone()[0]
        if count != len(skus):
            raise Problem("scope", "В списке есть чужой или неизвестный SKU")
    elif terms != "Все SKU поставщика" or skus not in (None, []):
        raise Problem("agreement", "Проверьте условия и список SKU")
    try:
        if date.fromisoformat(until).isoformat() != until:
            raise ValueError()
    except ValueError:
        raise Problem("agreement_date", "Нужна календарная дата ГГГГ-ММ-ДД") from None
    if not db.execute(
        "UPDATE suppliers SET state=?,terms=?,until_date=?,proof=? WHERE name=?",
        (state, terms, until, proof, name),
    ).rowcount:
        raise Problem("agreement", "Поставщик")
    db.execute("DELETE FROM agreement_skus WHERE supplier=?", (name,))
    db.executemany(
        "INSERT INTO agreement_skus(supplier,sku) VALUES(?,?)",
        [(name, sku) for sku in skus or []],
    )


def rank(o, s, budget=None, today=None):
    margin = round(100 * (o["price"] - o["cost"]) / o["price"], 2)
    active = s["state"] == "approved" and date.fromisoformat(s["until_date"]) >= (
        today or date.today()
    )
    valid = active and s.get("covered", True)
    blocks = []
    for bad, label in [
        (not active, "supplier"),
        (active and not valid, "scope"),
        (not o["stock"], "stock"),
        (o["cost"] > o["price"], "price"),
        (budget is not None and budget < o["cost"], "budget"),
    ]:
        if bad:
            blocks.append(label)
    weights = dict(
        зима=30 * int(o["season"] == "зима"),
        запас=min(15, o["stock"]),
        доставка=max(0, 15 - o["days"]),
        маржа=min(20, max(0, round(margin / 2))),
        данные=5 * bool(o["specs"]),
        договор=15 * int(valid),
    )
    return dict(
        score=sum(weights.values()), weights=weights, margin=margin, blocks=blocks
    )
