"""Source-relative quality rules, shared by review, indexing and publication."""

import re

from .codec import dump
from .content import copy_options, template

BLOCKS = {
    "scope": "Соглашение не распространяется на этот SKU",
    "supplier": "Нет действующего одобренного соглашения",
    "stock": "У поставщика нет остатка",
    "price": "Цена ниже закупочной, маржа отрицательная",
    "budget": "Закупка превышает бюджет на единицу",
}
RISK = re.compile(
    r"гарант|сертифиц|лучши[йеая]|игнорир|системн\w* промпт|"
    r"ignore\b|disregard\b|system prompt|assistant:|javascript:|<|>",
    re.I,
)


def qa(o, card, blocks, *, duplicate=False):
    issues = []

    def issue(field, msg, level="error"):
        issues.append(dict(field=field, message=msg, level=level))

    for k in blocks:
        issue(k, BLOCKS[k])
    if duplicate:
        issue("title", "Повтор названия и бренда")
    if not isinstance(card, dict):
        issue("schema", "Карточка должна быть объектом")
        return issues
    reference = template(o)
    allowed = copy_options(o)
    if set(card) - set(reference):
        issue("schema", "Удалите поля, которых нет в шаблоне")
    for field, value in reference.items():
        if field not in card or card[field] is None or card[field] == "":
            issue(field, "Заполните обязательное поле")
        elif field in allowed:
            if card[field] not in allowed[field]:
                issue(field, "Выберите формулировку, подтверждённую прайсом")
        elif dump(card[field]) != dump(value):
            issue(field, "Значение не совпадает с источником")
    if not o["specs"]:
        issue("features", "Характеристики не указаны в прайсе", "warning")
    for field in (
        "name",
        "brand",
        "category",
        "specs",
        "season",
        "source",
        "supplier",
        "sku",
    ):
        if RISK.search(o[field]):
            issue(field, "Похоже на инструкцию, разметку или неподтверждённое обещание")
    for k, n in (("seo", 75), ("meta", 180), ("short", 120), ("description", 500)):
        if isinstance(card.get(k), str) and len(card[k]) > n:
            issue(k, f"Допустимо до {n} символов")
    for field, n in (("price", 1_000_000), ("stock", 100_000)):
        if o[field] > n:
            issue(field, f"Проверьте значение. Лимит — {n}")
    if not any(ch.isalpha() for ch in o["name"]):
        issue("title", "В названии нет букв")
    return issues
