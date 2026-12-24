"""Generate product copy. Only text choices, never facts or approval, come from a model."""

from .codec import loads
from .errors import Problem

FACTS = ("sku", "category", "brand", "price", "stock", "currency", "source")


def copy_options(o):
    name = o["name"]
    brand = o["brand"]
    base = f"{name} · {brand}"
    details = f"{base}. Категория — {o['category']}. Сезон — {o['season']}."
    specs = f" {o['specs']}." if o["specs"] else ""
    other = f"{name} от бренда {brand}. Сезон — {o['season']}.{specs}"
    return {
        "short": [base, f"{brand} · {name}"],
        "description": [details, other, base],
        "seo": [base, f"{name} — {brand} | {o['category']}"],
        "meta": [details, other],
    }


def template(o, style="detailed"):
    options = copy_options(o)
    text = {key: values[0] for key, values in options.items()}
    if style == "terse":
        text["description"] = text["short"]
    return dict(
        **{k: o[k] for k in FACTS},
        title=o["name"],
        **text,
        features=[o["specs"]] if o["specs"] else [],
        warnings=[] if o["specs"] else ["Нет характеристик"],
    )


def generate(o, provider=None):
    if provider is None:
        return template(o)
    raw = provider(o)
    if not isinstance(raw, str) or len(raw) > 6000:
        raise Problem("provider_schema", "Модель не вернула текст карточки", 502)
    try:
        result = loads(raw)
    except (ValueError, RecursionError):
        raise Problem(
            "provider_json", "Ответ модели содержит некорректный JSON", 502
        ) from None
    options = copy_options(o)
    if (
        not isinstance(result, dict)
        or set(result) != set(options) | {"flag"}
        or type(result["flag"]) is not bool
    ):
        raise Problem("provider_schema", "Ответ модели не соответствует схеме", 502)
    if result.pop("flag"):
        raise Problem(
            "provider_flag",
            "Модель отметила риск. Проверьте исходные данные вручную.",
            422,
        )
    if any(result[key] not in choices for key, choices in options.items()):
        raise Problem(
            "provider_claim", "В тексте модели есть неподтверждённые сведения", 502
        )
    return {**template(o), **result}
