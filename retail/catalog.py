"""Small server-side views. Only visible rows are decoded and checked in Python."""

import json
from datetime import date

from .content import copy_options, template
from .quality import qa
from .errors import Problem
from .indexing import fold
from .ranking import rank

PARAMS = {"view", "page", "page_size", "q", "filter", "focus", "supplier", "import_id"}
STATES = ("draft", "review", "approved", "rejected", "published", "error")
FILTERS = {
    "overview": (),
    "items": ("new", "pending", "prospects", "blocked", "ready", *STATES),
    "cards": ("pending", "blocked", "ready", *STATES),
    "store": (),
    "suppliers": ("new", "draft", "pending", "approved", "rejected", "expired"),
    "imports": ("issues",),
    "events": (
        "info",
        "warning",
        "error",
        "agreement",
        "llm",
        "publish",
        "check",
        "import",
        "refresh_demo",
    ),
    "history": (),
}

# 'today' is bound once per snapshot. Only the agreement can expire between writes.
CATALOG = """WITH joined AS (
    SELECT o.sku,o.data AS offer,o.supplier,o.search_text,o.cost,o.duplicate,o.base_score,
           s.state AS agreement,s.until_date,(s.state='approved' AND s.until_date>=:today) AS active,
           (s.terms='Все SKU поставщика' OR (s.terms='Выбранные SKU' AND EXISTS(
              SELECT 1 FROM agreement_skus a WHERE a.supplier=o.supplier AND a.sku=o.sku))) AS covered,
           coalesce(c.state,'new') AS state,c.data AS card,
           (o.ineligible OR coalesce(c.invalid,0)) AS invalid
      FROM offers o JOIN suppliers s ON s.name=o.supplier LEFT JOIN cards c USING(sku)
), scoped AS (
    SELECT *, (active AND covered) AS valid FROM joined
), catalog AS (
    SELECT *, (invalid OR NOT valid) AS blocked, base_score + 15*valid AS score FROM scoped
)"""


def validate_query(p):
    view = p.get("view", "items")
    if not isinstance(view, str) or view not in FILTERS:
        raise Problem("view", "Неизвестный раздел")
    for key, limit in (
        ("page", 1_000_000),
        ("page_size", 50),
        ("import_id", 2**63 - 1),
    ):
        value = p.get(key, 1)
        if type(value) is not int or not 1 <= value <= limit:
            raise Problem(
                "pagination", f"{key} должно быть целым числом от 1 до {limit}"
            )
    for key in ("q", "focus", "supplier", "filter"):
        if (
            not isinstance(p.get(key, ""), str)
            or len(p.get(key, "")) > 160
            or "\x00" in p.get(key, "")
        ):
            raise Problem("query", "Нужен текст запроса до 160 символов")
    if p.get("filter", "") not in ("", *FILTERS[view]):
        raise Problem("filter", "Недоступный фильтр раздела")
    if view == "history" and not p.get("supplier"):
        raise Problem("supplier", "Для истории нужен поставщик")
    if "import_id" in p and (view != "imports" or p["action"] != "read"):
        raise Problem("import_id", "Прайс можно открыть на вкладке импорта")


def _page(db, p, table, where, order, bindings, *, prefix="", fields="*"):
    # SQL fragments are internal constants. Even the search pattern is a bound literal.
    base = f" FROM {table} WHERE {where}"
    n = db.execute(f"{prefix} SELECT count(*)" + base, bindings).fetchone()[0]
    page = p.get("page", 1)
    size = p.get("page_size", 10 if "view" in p else 40)
    pages = (n + size - 1) // size
    info = dict(
        page=page,
        page_size=size,
        total=n,
        pages=pages,
        has_next=page < pages,
        has_previous=page > 1,
    )
    sql = (
        f"{prefix} SELECT {fields}"
        + base
        + f" ORDER BY {order} LIMIT :size OFFSET :offset"
    )
    rows = db.execute(sql, dict(bindings, size=size, offset=(page - 1) * size))
    return info, [dict(r) for r in rows]


def _item(row, today, budget=None):
    offer = json.loads(row["offer"])
    card = json.loads(row["card"]) if row["card"] else None
    score = rank(
        offer,
        {
            "state": row["agreement"],
            "until_date": row["until_date"],
            "covered": row["covered"],
        },
        budget,
        today,
    )
    issues = qa(
        offer,
        card if card is not None else template(offer),
        score["blocks"],
        duplicate=row["duplicate"],
    )
    if row["state"] == "error":
        issues.append(
            dict(
                field="provider",
                level="error",
                message="Генерация не удалась. Проверьте журнал и повторите.",
            )
        )
    return dict(
        offer=offer,
        duplicate=bool(row["duplicate"]),
        card=card,
        state=row["state"],
        issues=issues,
        blocked=bool(row["blocked"] or any(i["level"] == "error" for i in issues)),
        **score,
    )


def get_item(db, sku, budget=None):
    today = date.today()
    row = db.execute(
        CATALOG + " SELECT * FROM catalog WHERE sku=:sku",
        dict(today=today.isoformat(), sku=sku),
    ).fetchone()
    if not row:
        raise Problem("unknown_sku", "Такого SKU нет в прайсе")
    return _item(row, today, budget)


def _products(db, p, bindings, today):
    view = p.get("view", "items")
    selected = p.get("filter", "")
    criteria = [
        "instr(search_text,:q)>0",
        "(:budget IS NULL OR cost<=:budget)",
        "(:supplier='' OR supplier=:supplier)",
    ]
    if view == "cards":
        criteria.append("state<>'new'")
    if view == "store":
        criteria.append("state='published' AND NOT blocked")
    if selected:
        criteria.append(
            {
                "ready": "NOT blocked",
                "blocked": "blocked",
                "pending": "NOT valid",
                "prospects": "NOT valid AND NOT invalid",
            }.get(selected, "state=:filter")
        )
    info, rows = _page(
        db,
        p,
        "catalog",
        " AND ".join(criteria),
        "(sku=:focus) DESC,score DESC,sku",
        bindings,
        prefix=CATALOG,
    )
    items = [_item(row, today) for row in rows]
    if view == "cards":
        for item in items:
            item["options"] = copy_options(item["offer"])
            item["template"] = template(item["offer"])
    if view == "store":
        items = [
            {"card": item["card"], "state": "published"}
            for item in items
            if not item["blocked"]
        ]
    return dict(items=items, pagination=info)


def _summary(db, bindings):
    return dict(
        db.execute(
            CATALOG
            + """ SELECT count(*) AS imported,
          count(CASE WHEN state='review' THEN 1 END) AS review,
          count(CASE WHEN state='approved' THEN 1 END) AS approved,
          count(CASE WHEN state='published' AND NOT blocked THEN 1 END) AS published,
          count(CASE WHEN blocked THEN 1 END) AS blocked,
          count(CASE WHEN NOT valid AND NOT invalid THEN 1 END) AS pending
          FROM catalog""",
            bindings,
        ).fetchone()
    )


def snapshot(db, p):
    today = date.today()
    view = p.get("view", "items")
    args = dict(
        today=today.isoformat(),
        q=fold(p.get("q", "").strip()),
        focus=p.get("focus", ""),
        supplier=p.get("supplier", ""),
        filter=p.get("filter", ""),
        budget=p.get("budget"),
    )
    if view == "overview":
        return {"counts": _summary(db, args)}
    if view == "suppliers":
        prefix = """WITH vendors AS (
               SELECT rowid AS seq, *, CASE WHEN state='approved' AND until_date<:today THEN 'expired'
                      ELSE state END AS effective FROM suppliers)"""
        info, rows = _page(
            db,
            p,
            "vendors",
            "instr(fold(name),:q)>0 AND (:filter='' OR effective=:filter)",
            "seq",
            args,
            prefix=prefix,
        )
        for row in rows:
            row["skus"] = (
                [
                    r[0]
                    for r in db.execute(
                        "SELECT sku FROM agreement_skus WHERE supplier=? ORDER BY sku",
                        (row["name"],),
                    )
                ]
                if row["terms"] == "Выбранные SKU"
                else []
            )
        return dict(suppliers=rows, pagination=info)
    if view in ("events", "history"):
        where = [
            "instr(fold(action||' '||coalesce(target,'')||' '||code||' '||result),:q)>0"
        ]
        if view == "history":
            where.append("action='agreement' AND code='ok' AND target=:supplier")
        elif args["filter"] in ("error", "warning", "info"):
            where.append("level=:filter")
        elif args["filter"]:
            where.append("action=:filter")
        info, rows = _page(db, p, "events", " AND ".join(where), "id DESC", args)
        return dict(events=rows, pagination=info)
    if view == "imports":
        if "import_id" in p:
            row = db.execute(
                "SELECT * FROM imports WHERE id=?", (p["import_id"],)
            ).fetchone()
            if not row:
                raise Problem("unknown_import", "Нет такого импорта", 404)
            detail = dict(row)
            if row["updated"]:
                detail["history"] = [
                    dict(r)
                    for r in db.execute(
                        """SELECT sku,previous_offer,previous_card,previous_state,previous_issues
                           FROM offer_history WHERE import_id=? ORDER BY sku""",
                        (row["id"],),
                    )
                ]
            return {"detail": detail}
        where = (
            "(:q='' OR instr(fold(raw),:q)>0) AND (:filter='' OR failed+conflicts>0)"
        )
        info, rows = _page(
            db,
            p,
            "imports",
            where,
            "id DESC",
            args,
            fields="id,created,added,repeats,conflicts,failed,updated",
        )
        return dict(imports=rows, pagination=info)
    result = _products(db, p, args, today)
    if PARAMS.isdisjoint(p):
        # Compatibility for the first local client. Explicit views never send unrelated collections.
        result.update(
            counts=_summary(db, args),
            suppliers=[
                dict(r)
                for r in db.execute("SELECT * FROM suppliers ORDER BY rowid LIMIT 20")
            ],
            events=[
                dict(r)
                for r in db.execute("SELECT * FROM events ORDER BY id DESC LIMIT 20")
            ],
            imports=[
                dict(r)
                for r in db.execute("SELECT * FROM imports ORDER BY id DESC LIMIT 1")
            ],
        )
    return result
