from datetime import date


def decide(db, name, state, terms, until, proof):
    if state not in ("draft", "pending", "approved", "rejected", "expired"):
        raise ValueError("Статус")
    if not all(
        isinstance(x, str) and x.strip() and len(x) <= 300
        for x in (terms, until, proof)
    ):
        raise ValueError("Условия, срок и основание обязательны")
    if terms != "Все SKU поставщика":
        raise ValueError("Поддерживается только весь прайс")
    date.fromisoformat(until)
    if not db.execute(
        "UPDATE suppliers SET state=?,terms=?,until_date=?,proof=? WHERE name=?",
        (state, terms, until, proof, name),
    ).rowcount:
        raise ValueError("Поставщик")


def rank(o, s, budget=None):
    margin = round(100 * (o["price"] - o["cost"]) / o["price"], 2)
    valid = (
        s["state"] == "approved" and date.fromisoformat(s["until_date"]) >= date.today()
    )
    blocks = []
    for bad, label in [
        (not valid, "supplier"),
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
