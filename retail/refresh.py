"""Explicit, atomic upgrade of still-identical rows from the first demo prices."""

import json
from functools import lru_cache

from .catalog import get_item
from .codec import dump
from .content import copy_options, template
from .errors import Problem
from .indexing import columns
from .intake import DEMO_FILES, FIX, PREVIOUS, normalize, records
from .publication import save
from .quality import qa


@lru_cache(maxsize=1)
def _revisions():
    """Only bundled, validated prices may supply replacements. No client data."""
    try:
        current = {}
        for name in DEMO_FILES:
            for row in records((FIX / name).read_text(encoding="utf-8")):
                new = normalize(row)
                if new["sku"] in current:
                    raise ValueError()
                current[new["sku"]] = new
        pairs = []
        for raw in records(PREVIOUS.read_text(encoding="utf-8")):
            old = normalize(raw)
            new = current[old["sku"]]
            field = "stock" if not old["stock"] else "specs"
            if (
                old[field]
                or not new[field]
                or new["source"] != old["source"] + "/v2"
                or new != {**old, field: new[field], "source": new["source"]}
                or qa(new, template(new), [])
            ):
                raise ValueError()
            pairs.append((old, new, field))
        if len({old["sku"] for old, _, _ in pairs}) != len(pairs):
            raise ValueError()
        return tuple(pairs)
    except (OSError, ValueError, KeyError) as exc:
        raise Problem(
            "demo_data", "Не удалось сверить версии демопрайсов", 503
        ) from exc


def _matches(db):
    for old, new, field in _revisions():
        row = db.execute(
            """SELECT o.data, o.duplicate, coalesce(c.state,'new') AS state,
                c.data AS card, c.issues FROM offers o LEFT JOIN cards c USING(sku)
                WHERE o.sku=?""",
            (old["sku"],),
        ).fetchone()
        if row and json.loads(row["data"]) == old:
            yield row, old, new, field


def preview(db):
    return [
        dict(
            sku=old["sku"],
            name=old["name"],
            supplier=old["supplier"],
            field=field,
            previous=old[field],
            current=new[field],
            source=new["source"],
            state=row["state"],
        )
        for row, old, new, field in _matches(db)
    ]


def _rebase(card, old, new):
    # Keep manual edits. Map an existing text choice to its updated wording.
    previous = copy_options(old)
    for field, variants in copy_options(new).items():
        if card.get(field) in previous[field]:
            card[field] = variants[previous[field].index(card[field])]
    before, facts = template(old), template(new)
    for field in ("source", "stock", "features", "warnings"):
        if facts[field] != before[field]:
            card[field] = facts[field]
    return card


def refresh(db, confirm):
    if confirm is not True:
        raise Problem("confirmation", "Подтвердите обновление демопрайсов")
    changes = list(_matches(db))
    if not changes:
        return "", "Нет доступных обновлений демо", {"code": "already_current"}
    report = [
        [i, "Обновлено", new["sku"]] for i, (_, _, new, _) in enumerate(changes, 1)
    ]
    raw = dump([new for _, _, new, _ in changes])
    import_id = db.execute(
        """INSERT INTO imports(raw, report, added, repeats, conflicts, failed, updated)
           VALUES(?,?,0,0,0,0,?)""",
        (raw, dump(report), len(changes)),
    ).lastrowid
    drafts = 0
    for row, old, new, _ in changes:
        sku = new["sku"]
        db.execute(
            """INSERT INTO offer_history(import_id,sku,previous_offer,previous_state,
               previous_card,previous_issues) VALUES(?,?,?,?,?,?)""",
            (import_id, sku, row["data"], row["state"], row["card"], row["issues"]),
        )
        # Preserve priority when another SKU with the same identity arrived later.
        _, _, search, _, score, blocked, _ = columns(
            db, new, duplicate=row["duplicate"]
        )
        db.execute(
            "UPDATE offers SET data=?,search_text=?,base_score=?,ineligible=? WHERE sku=?",
            (dump(new), search, score, blocked, sku),
        )
        if row["card"] and row["state"] != "error":
            item = get_item(db, sku)
            card = _rebase(item["card"], old, new)
            issues = qa(new, card, item["blocks"], duplicate=item["duplicate"])
            save(db, new, "draft", card, issues)
            drafts += 1
    skus = ", ".join(r[2] for r in report)
    result = f"Обновлено позиций — {len(changes)} · {skus}"
    if drafts:
        result += f" · Карточек для повторной проверки — {drafts}"
    return str(import_id), result, {}
