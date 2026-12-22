import json
import sqlite3
from contextlib import closing
from .intake import schema, dump, ingest, FIX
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
        raise ValueError("SKU")
    state, card, o = item["state"], item["card"], item["offer"]
    if state == "published":
        if a == "publish" and not item["blocked"]:
            return "published"
        raise ValueError("Опубликовано")
    if a in ("generate", "llm"):
        if (
            a == "llm"
            and db.execute("select count(*) from events where action='llm'").fetchone()[
                0
            ]
            >= 5
        ):
            raise ValueError("Лимит 5")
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
        raise ValueError("Проверьте этап, договор и ошибки QA")
    issues = qa(o, card, item["blocks"]) if card is not None else []
    if state == "review" and any(x["level"] == "error" for x in issues):
        state = "draft"
    db.execute(
        "replace into cards values(?,?,?,?)",
        (o["sku"], state, dump(card), dump(issues)),
    )
    return state + (" · сбой провайдера" if state == "error" else " " + dump(issues))


def run(path, p):
    with closing(sqlite3.connect(path)) as db, db:
        db.row_factory = sqlite3.Row
        schema(db)
        db.execute("BEGIN IMMEDIATE")
        rev = db.execute("select coalesce(max(id),0) from events").fetchone()[0]
        a = p["action"]
        if not isinstance(a, str) or not isinstance(p.get("sku", ""), str):
            raise ValueError("Команда")
        b = p.get("budget")
        if b is not None and (type(b) is not int or b < 0):
            raise ValueError("Бюджет")
        if a != "read":
            if type(p["revision"]) is not int or p["revision"] != rev:
                raise ValueError("Устарело — обновите страницу")
            result = "OK"
            if a == "demo":
                for f in sorted(FIX.glob("*.*")):
                    if f.suffix in (".csv", ".json"):
                        ingest(db, f.read_text(encoding="utf8"))
            elif a == "reset" and p.get("confirm") is True:
                for t in ("imports", "cards", "offers", "suppliers", "events"):
                    db.execute("delete from " + t)
            elif a == "import":
                result = str(len(ingest(db, p["raw"]))) + " строк"
            elif a == "agreement":
                decide(db, **p["agreement"])
                result = dump(p["agreement"])
            else:
                result = transition(db, p, snapshot(db, b)["items"])
            rev = db.execute(
                "insert into events(action,target,result) values(?,?,?)",
                (a, p.get("sku", ""), result),
            ).lastrowid
        return dict(revision=rev, **snapshot(db, b))
