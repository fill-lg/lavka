import csv
import io
from itertools import islice
import json
import re
from pathlib import Path

from .codec import dump as dump
from .errors import Problem
from .indexing import columns, totals
from .storage import schema as schema

FIX = Path(__file__).resolve().parents[1] / "fixtures"
DEMO_FILES = ("0.csv", "1.csv", "home.json")
PREVIOUS = FIX / "archive" / "previous.json"
FIELDS = "supplier sku name category brand cost price currency stock specs season days source".split()
RU = "поставщик артикул название категория бренд закупка цена валюта остаток характеристики сезон дни источник".split()
ALIASES = dict(zip(RU, FIELDS))
ALIASES.update(
    {
        "vendor": "supplier",
        "product_name": "name",
        "наименование": "name",
        "purchase_price": "cost",
        "закупочная цена": "cost",
        "цена закупки": "cost",
        "retail_price": "price",
        "ррц": "price",
        "розничная цена": "price",
        "qty": "stock",
        "наличие": "stock",
        "attributes": "specs",
        "параметры": "specs",
        "seasonality": "season",
        "сезонность": "season",
        "lead_time_days": "days",
        "срок поставки": "days",
        "срок поставки, дней": "days",
        "source_url": "source",
        "ссылка": "source",
    }
)


def _json_row(pairs):
    # Reject repeated fields in this record, without losing other valid rows.
    row = dict(pairs)
    return row if len(row) == len(pairs) else None


def _column(key):
    key = str(key).strip().casefold()
    return ALIASES.get(key, key)


def _records(data):
    if data.startswith("["):
        try:
            return json.loads(
                data, object_pairs_hook=_json_row, parse_constant=lambda _: object()
            )
        except (ValueError, RecursionError):
            raise Problem(
                "bad_file", "Неверный JSON прайса. Ожидается массив товаров."
            ) from None
    if not data:
        raise Problem("empty_file", "Прайс пуст")
    header = data.splitlines()[0]
    reader = csv.DictReader(
        io.StringIO(data, newline=""),
        delimiter=max(",;\t", key=header.count),
        strict=True,
    )
    names = [_column(name) for name in reader.fieldnames or []]
    if len(set(names)) != len(names):
        raise Problem(
            "duplicate_columns", "Повтор заголовков или две колонки для одного поля"
        )
    if set(names) - set(FIELDS) or not set(FIELDS) - {"specs"} <= set(names):
        raise Problem(
            "columns", "Проверьте заголовки CSV, разделитель и обязательные колонки"
        )
    return reader


def normalize(row):
    if not isinstance(row, dict):
        raise ValueError("Нужен объект без повторных ключей")
    out = {}
    for key, value in row.items():
        field = _column(key)
        if field in out or field not in FIELDS:
            raise ValueError("Лишняя или повторяющаяся колонка")
        if field == "specs" and value is None:
            value = ""
        if field in ("price", "cost") and (
            type(value) not in (str, int) or not str(value).strip()
        ):
            raise ValueError(field + " — маржа неизвестна, проверьте цену")
        if type(value) not in (str, int) or (
            type(value) is int
            and field not in ("price", "cost", "stock", "days", "sku")
        ):
            raise ValueError(field + " — неверный тип")
        value = str(value).strip()
        if len(value) > 160 or not value.isprintable():
            raise ValueError(field + " — проверьте длину и управляющие символы")
        out[field] = value
    out.setdefault("specs", "")
    for k in FIELDS:
        if k != "specs" and not out.get(k):
            reason = (
                "маржа неизвестна, нет цены"
                if k in ("price", "cost")
                else "обязательное поле"
            )
            raise ValueError(f"{k} — {reason}")
    for k in ("price", "cost", "stock", "days"):
        if not re.fullmatch("[0-9]{1,8}", out[k]):
            reason = (
                "маржа неизвестна, нужна целая цена"
                if k in ("price", "cost")
                else "нужно целое неотрицательное число"
            )
            raise ValueError(f"{k} — {reason}")
        out[k] = int(out[k])
    if not out["price"] or not out["cost"] or out["currency"] != "RUB":
        raise ValueError("Маржа неизвестна. Нужны положительные цены в целых RUB")
    return out


def records(raw):
    if not isinstance(raw, str) or len(raw.encode()) > 256000:
        raise Problem("file_size", "Прайс должен быть строкой UTF-8 до 256 КБ")
    data = raw.lstrip("\ufeff").strip()
    try:
        rows = list(islice(_records(data), 501))
    except csv.Error:
        raise Problem("bad_csv", "Проверьте кавычки и длину полей в CSV") from None
    if len(rows) > 500:
        raise Problem("row_limit", "Максимум 500 строк")
    if not rows:
        raise Problem("empty_file", "Нет строк")
    return rows


def ingest(db, raw):
    report = []
    for i, row in enumerate(records(raw), 1):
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
    db.execute(
        """INSERT INTO imports(raw,report,added,repeats,conflicts,failed)
        VALUES(?,?,?,?,?,?)""",
        (raw, dump(report), *totals(report)),
    )
    return report
