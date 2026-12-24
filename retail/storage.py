"""Versioned retail database. The game database never enters this module."""

import json
import sqlite3
import sys
from contextlib import closing, contextmanager

from .content import template
from .errors import Problem

from .indexing import columns, fold, invalid, totals

VERSION = 6
ACTIONS = (
    "read",
    "reset",
    "demo",
    "refresh_demo",
    "import",
    "agreement",
    "generate",
    "llm",
    "edit",
    "check",
    "reject",
    "approve",
    "publish",
)


def _v1(db):
    db.execute("""CREATE TABLE suppliers(name TEXT PRIMARY KEY, state TEXT DEFAULT 'new',
      terms TEXT DEFAULT '', until_date TEXT DEFAULT '', proof TEXT DEFAULT '')""")
    db.execute("CREATE TABLE offers(sku TEXT PRIMARY KEY, data TEXT NOT NULL)")
    db.execute("CREATE TABLE imports(raw TEXT, report TEXT)")
    db.execute(
        "CREATE TABLE cards(sku TEXT PRIMARY KEY, state TEXT, data TEXT, issues TEXT)"
    )
    db.execute("""CREATE TABLE events(id INTEGER PRIMARY KEY AUTOINCREMENT,
        created TEXT DEFAULT CURRENT_TIMESTAMP, action TEXT, target TEXT, result TEXT)""")


def _v2(db):
    # Old clients used max(events.id) as their optimistic locking token.
    db.execute("""CREATE TABLE workflow (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
        revision INTEGER NOT NULL, calls INTEGER NOT NULL)""")
    db.execute("""INSERT INTO workflow SELECT 1, coalesce(max(id),0),
        count(CASE WHEN action='llm' THEN 1 END) FROM events""")
    db.execute("ALTER TABLE events ADD COLUMN level TEXT NOT NULL DEFAULT 'info'")
    db.execute("ALTER TABLE events ADD COLUMN code TEXT NOT NULL DEFAULT 'ok'")
    db.execute("ALTER TABLE events ADD COLUMN status INTEGER NOT NULL DEFAULT 200")
    db.execute("ALTER TABLE events ADD COLUMN revision INTEGER")
    db.execute("UPDATE events SET revision=id")
    db.execute("""UPDATE events SET level='error',code='provider_error'
        WHERE action='llm' AND result LIKE 'error%'""")
    for event_id, payload in db.execute(
        "SELECT id,result FROM events WHERE action='agreement'"
    ):
        db.execute(
            "UPDATE events SET target=? WHERE id=?",
            (json.loads(payload)["name"], event_id),
        )
    db.execute("CREATE INDEX event_level ON events(level, id)")
    db.execute("CREATE INDEX event_target ON events(action, target, id)")


def _v3(db):
    for definition in (
        "supplier TEXT",
        "identity_key TEXT",
        "search_text TEXT",
        "cost INTEGER",
        "base_score INTEGER",
        "ineligible INTEGER",
        "duplicate INTEGER",
    ):
        db.execute("ALTER TABLE offers ADD COLUMN " + definition)
    db.execute("CREATE INDEX offer_identity ON offers(identity_key)")
    db.execute("CREATE INDEX offer_supplier ON offers(supplier)")
    db.execute("CREATE INDEX offer_cost ON offers(cost)")
    db.execute("ALTER TABLE cards ADD COLUMN invalid INTEGER NOT NULL DEFAULT 0")
    db.execute("CREATE INDEX card_state ON cards(state)")
    # Existing published SKUs retain priority when v1 contains duplicates.
    for (
        sku,
        raw,
        card,
        state,
    ) in db.execute("""SELECT o.sku,o.data,c.data,c.state FROM offers o
        LEFT JOIN cards c USING(sku) ORDER BY CASE WHEN c.state='published' THEN 0 ELSE 1 END,o.sku"""):
        offer = json.loads(raw)
        db.execute(
            """UPDATE offers SET supplier=?,identity_key=?,search_text=?,cost=?,
            base_score=?,ineligible=?,duplicate=? WHERE sku=?""",
            (*columns(db, offer), sku),
        )
        if state:
            blocked = (
                state == "error" or not card or invalid(offer, json.loads(card) or {})
            )
            db.execute("UPDATE cards SET invalid=? WHERE sku=?", (int(blocked), sku))
    db.execute("ALTER TABLE imports RENAME TO old_imports")
    db.execute("""CREATE TABLE imports(id INTEGER PRIMARY KEY AUTOINCREMENT,
        created TEXT DEFAULT CURRENT_TIMESTAMP, raw TEXT NOT NULL, report TEXT NOT NULL,
        added INTEGER, repeats INTEGER, conflicts INTEGER, failed INTEGER)""")
    for rowid, raw, report in db.execute("SELECT rowid,raw,report FROM old_imports"):
        db.execute(
            """INSERT INTO imports VALUES(?,NULL,?,?,?,?,?,?)""",
            (rowid, raw, report, *totals(json.loads(report))),
        )
    db.execute("DROP TABLE old_imports")


def _v4(db):
    db.execute("""CREATE TABLE attempts(
        id INTEGER PRIMARY KEY AUTOINCREMENT, sku TEXT NOT NULL, provider TEXT NOT NULL,
        started TEXT DEFAULT CURRENT_TIMESTAMP, finished TEXT, revision INTEGER NOT NULL,
        outcome TEXT NOT NULL DEFAULT 'running', elapsed_ms INTEGER, prompt_tokens INTEGER,
        completion_tokens INTEGER)""")
    db.execute("CREATE INDEX attempts_by_sku ON attempts(sku,id)")
    db.execute("""CREATE UNIQUE INDEX one_flight ON attempts(sku,revision)
        WHERE outcome='running'""")
    # Rules for source safety and allowed text evolved. Refresh their cached flags.
    for (
        sku,
        raw,
        card,
        state,
    ) in db.execute("""SELECT o.sku,o.data,c.data,c.state FROM offers o
            LEFT JOIN cards c USING(sku)"""):
        offer = json.loads(raw)
        unsafe = (
            invalid(offer, template(offer))
            or not offer["stock"]
            or offer["cost"] > offer["price"]
        )
        db.execute(
            "UPDATE offers SET ineligible=(duplicate OR ?) WHERE sku=?",
            (int(unsafe), sku),
        )
        if state:
            blocked = (
                state == "error" or not card or invalid(offer, json.loads(card) or {})
            )
            db.execute("UPDATE cards SET invalid=? WHERE sku=?", (int(blocked), sku))


def _v5(db):
    db.execute("""CREATE TABLE agreement_skus(
        supplier TEXT NOT NULL REFERENCES suppliers(name), sku TEXT NOT NULL REFERENCES offers(sku),
        PRIMARY KEY(supplier,sku))""")


def _v6(db):
    db.execute("ALTER TABLE imports ADD COLUMN updated INTEGER NOT NULL DEFAULT 0")
    db.execute("""CREATE TABLE offer_history(
        import_id INTEGER NOT NULL REFERENCES imports(id),
        sku TEXT NOT NULL REFERENCES offers(sku),
        previous_offer TEXT NOT NULL, previous_state TEXT NOT NULL,
        previous_card TEXT, previous_issues TEXT,
        PRIMARY KEY(import_id,sku))""")


def schema(db):
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version == VERSION:
        return
    with db:
        db.execute("BEGIN IMMEDIATE")
        # A concurrent request may have finished the migration while we waited.
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > VERSION:
            raise Problem(
                "schema_version", "База создана более новой версией Лавки", 503
            )
        for migrate in (_v1, _v2, _v3, _v4, _v5, _v6)[version:]:
            migrate(db)
        db.execute(f"PRAGMA user_version={VERSION}")


@contextmanager
def transaction(path, *, write=False):
    with closing(sqlite3.connect(path, timeout=4)) as db:
        db.row_factory = sqlite3.Row
        db.create_function("fold", 1, fold)
        db.execute("PRAGMA foreign_keys=ON")
        schema(db)
        with db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db


def revision(db):
    return db.execute("SELECT revision FROM workflow").fetchone()[0]


def check_revision(db, requested):
    if type(requested) is not int or requested < 0:
        raise Problem("revision_required", "Укажите целую неотрицательную ревизию")
    if requested != revision(db):
        raise Problem(
            "stale_revision",
            "Данные изменились в другой вкладке. Обновите список.",
            409,
        )


def event(
    db, action, target, result, *, code="ok", level="info", status=200, change=False
):
    if change:
        db.execute("UPDATE workflow SET revision=revision+1")
    return db.execute(
        """INSERT INTO events(action,target,result,code,level,status,revision)
        VALUES(?,?,?,?,?,?,?)""",
        (action, target, result, code, level, status, revision(db)),
    ).lastrowid


def record_failure(path, problem, command=None):
    """Log after rollback, with no arbitrary body, URL, credentials or exception text."""
    command = command if isinstance(command, dict) else {}
    action = command.get("action")
    if action not in ACTIONS:
        action = "http"
    try:
        with transaction(path, write=True) as db:
            sku = command.get("sku")
            target = ""
            if (
                isinstance(sku, str)
                and db.execute("SELECT 1 FROM offers WHERE sku=?", (sku,)).fetchone()
            ):
                target = sku
            return event(
                db,
                action,
                target,
                str(problem),
                code=problem.code,
                level="error",
                status=problem.status,
            )
    except (sqlite3.Error, ValueError, KeyError, TypeError):
        # If the store itself is unavailable there is nowhere safe to persist it.
        print("retail audit unavailable", problem.code, file=sys.stderr)
        return None
