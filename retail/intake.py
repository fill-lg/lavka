import csv
import io
import json
import re
from pathlib import Path

FIX = Path(__file__).resolve().parents[1] / "fixtures"
FIELDS = "supplier sku name category brand cost price currency stock specs season days source".split()
RU = "поставщик артикул название категория бренд закупка цена валюта остаток характеристики сезон дни источник".split()
ALIASES = dict(zip(RU, FIELDS))


def dump(x):
    return json.dumps(x, ensure_ascii=False, allow_nan=False)


def schema(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS suppliers(name TEXT PRIMARY KEY, state TEXT DEFAULT 'new',
      terms TEXT DEFAULT '', until_date TEXT DEFAULT '', proof TEXT DEFAULT '');
    CREATE TABLE IF NOT EXISTS offers(sku TEXT PRIMARY KEY, data TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS imports(raw TEXT, report TEXT);
    CREATE TABLE IF NOT EXISTS cards(sku TEXT PRIMARY KEY, state TEXT, data TEXT, issues TEXT);
    CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT,
      created TEXT DEFAULT CURRENT_TIMESTAMP, action TEXT, target TEXT, result TEXT);
    PRAGMA user_version=1;
    """)


def normalize(row):
    if not isinstance(row, dict):
        raise ValueError("Ожидается объект")
    out = {}
    for key, value in row.items():
        key = str(key).strip().lower()
        field = ALIASES.get(key, key)
        if field in out or field not in FIELDS:
            raise ValueError("Конфликт колонок: " + field[:50])
        if type(value) not in (str, int) or len(str(value)) > 160:
            raise ValueError(field)
        out[field] = str(value).strip()
    out.setdefault("specs", "")
    for k in FIELDS:
        if k != "specs" and not out.get(k):
            raise ValueError(k)
    for k in ("price", "cost", "stock", "days"):
        if not re.fullmatch("[0-9]{1,8}", out[k]):
            raise ValueError(k)
        out[k] = int(out[k])
    if not out["price"] or not out["cost"] or out["currency"] != "RUB":
        raise ValueError("Нужны положительные цены в целых RUB")
    return out


def ingest(db, raw):
    if not isinstance(raw, str) or len(raw.encode()) > 256000:
        raise ValueError("Лимит 256 КБ")
    data = raw.lstrip("\ufeff").strip()
    if data.startswith("["):
        rows = json.loads(data)
    else:
        header = data.partition("\n")[0]
        rows = csv.DictReader(
            io.StringIO(data), delimiter=max(",;\t", key=header.count), strict=True
        )
        if len(set(rows.fieldnames or [])) != len(rows.fieldnames or []):
            raise ValueError("Повтор заголовков")
    report = []
    for i, row in enumerate(rows, 1):
        if i > 500:
            raise ValueError("Максимум 500 строк")
        try:
            item = normalize(row)
        except ValueError as exc:
            report.append([i, "Ошибка", str(exc)])
            continue
        sku = item["sku"]
        old = db.execute("SELECT data FROM offers WHERE sku=?", (sku,)).fetchone()
        if old:
            status = "Повтор" if json.loads(old[0]) == item else "Конфликт"
        else:
            db.execute(
                "INSERT OR IGNORE INTO suppliers(name) VALUES(?)", (item["supplier"],)
            )
            db.execute("INSERT INTO offers VALUES(?,?)", (sku, dump(item)))
            status = "Добавлено"
        report.append([i, status, sku])
    if not report:
        raise ValueError("Нет строк")
    db.execute("INSERT INTO imports VALUES(?,?)", (raw, dump(report)))
    return report
