import csv
import io
import json
import re
from pathlib import Path

from .codec import dump as dump, loads
from .errors import Problem
from .indexing import columns, totals
from .storage import schema as schema

FIX = Path(__file__).resolve().parents[1] / "fixtures"
FIELDS = "supplier sku name category brand cost price currency stock specs season days source".split()
RU = "поставщик артикул название категория бренд закупка цена валюта остаток характеристики сезон дни источник".split()
ALIASES = dict(zip(RU, FIELDS))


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
        raise Problem("file_size", "Прайс должен быть строкой UTF-8 до 256 КБ")
    data = raw.lstrip("\ufeff").strip()
    if data.startswith("["):
        try:
            rows = loads(data)
        except (ValueError, RecursionError):
            raise Problem(
                "bad_file", "Неверный JSON прайса или повтор ключей"
            ) from None
    else:
        header = data.partition("\n")[0]
        rows = csv.DictReader(
            io.StringIO(data), delimiter=max(",;\t", key=header.count), strict=True
        )
        if len(set(rows.fieldnames or [])) != len(rows.fieldnames or []):
            raise Problem("duplicate_columns", "Повтор заголовков")
    report = []
    for i, row in enumerate(rows, 1):
        if i > 500:
            raise Problem("row_limit", "Максимум 500 строк")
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
            db.execute(
                """INSERT INTO offers(sku,data,supplier,identity_key,search_text,cost,base_score,ineligible,duplicate)
                VALUES(?,?,?,?,?,?,?,?,?)""",
                (sku, dump(item), *columns(db, item)),
            )
            status = "Добавлено"
        report.append([i, status, sku])
    if not report:
        raise Problem("empty_file", "Нет строк")
    db.execute(
        """INSERT INTO imports(raw,report,added,repeats,conflicts,failed)
        VALUES(?,?,?,?,?,?)""",
        (raw, dump(report), *totals(report)),
    )
    return report
