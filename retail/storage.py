"""Versioned retail database. The game database never enters this module."""

import json
import sqlite3
import sys
from contextlib import closing, contextmanager

from .errors import Problem

VERSION = 2
ACTIONS = (
    "read",
    "reset",
    "demo",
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
        for migrate in (_v1, _v2)[version:]:
            migrate(db)
        db.execute(f"PRAGMA user_version={VERSION}")


@contextmanager
def transaction(path, *, write=False):
    with closing(sqlite3.connect(path, timeout=4)) as db:
        db.row_factory = sqlite3.Row
        db.create_function("fold", 1, str.casefold)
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
