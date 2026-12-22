"""Measure the template or a deliberately selected loopback model on identical inputs."""

import argparse
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from statistics import median

from .checks import negative_cases
from retail.content import generate, template
from retail.errors import Problem
from retail.intake import FIX, ingest
from retail.providers import availability, model
from retail.quality import qa
from retail.storage import schema

REQUIRED = "sku category brand price stock currency source title short description features seo meta warnings".split()
FACTS = "sku category brand price stock currency source".split()


def read_set(db):
    schema(db)
    for name in ("0.csv", "1.csv", "home.json"):
        report = ingest(db, (FIX / name).read_text(encoding="utf-8"))
        if any(row[1] != "Добавлено" for row in report):
            raise ValueError(f"Invalid eval file {name}")
    offers = [
        json.loads(r[0]) for r in db.execute("SELECT data FROM offers ORDER BY sku")
    ]
    if len(offers) != 30:
        raise ValueError("Expected 30 evaluation offers")
    return offers


def expected_type(key):
    if key in ("stock", "price"):
        return int
    return list if key in ("features", "warnings") else str


def measure(o, local):
    entry = dict(
        sku=o["sku"],
        structure=False,
        facts=False,
        complete=False,
        manual=True,
        changed=False,
        issues=[],
        prompt_tokens=None,
        completion_tokens=None,
    )
    start = time.perf_counter()
    try:
        if local:
            reply = model(o)
            entry.update(
                prompt_tokens=reply.prompt_tokens,
                completion_tokens=reply.completion_tokens,
            )
            c = generate(o, lambda _: reply.content)
        else:
            c = generate(o)
    except Problem as exc:
        entry["issues"] = [exc.code]
        return entry
    finally:
        entry["ms"] = round((time.perf_counter() - start) * 1000, 3)
    entry["structure"] = set(c) == set(REQUIRED) and all(
        type(c[k]) is expected_type(k) for k in REQUIRED
    )
    entry["complete"] = all(c.get(k) not in (None, "") for k in REQUIRED)
    entry["facts"] = (
        all(c.get(k) == o[k] for k in FACTS)
        and c.get("title") == o["name"]
        and c.get("features") == ([o["specs"]] if o["specs"] else [])
    )
    baseline = template(o)
    entry["changed"] = c != baseline
    if entry["changed"]:
        entry["differences"] = {
            k: dict(template=baseline.get(k), local=v)
            for k, v in c.items()
            if baseline.get(k) != v
        }
    issues = qa(o, c, ["stock"] if not o["stock"] else [])
    entry["issues"] = [i["level"] + "." + i["field"] for i in issues]
    entry["manual"] = bool(issues)
    return entry


def evaluate(local):
    if local and availability() != "local":
        raise ValueError(
            "--local принимает только RETAIL_URL вида http://127.0.0.1:порт/v1/chat/completions и RETAIL_MODEL"
        )
    with closing(sqlite3.connect(":memory:")) as db:
        offers = read_set(db)
        items = [measure(o, local) for o in offers]
        cases = {} if local else negative_cases(db, offers[0])
    size = len(items)

    def count(k):
        return sum(row[k] for row in items)

    metrics = {k: f"{count(k)}/{size}" for k in ("structure", "facts", "complete")}
    metrics.update(
        manual=count("manual"),
        errors=sum(
            any(not i.startswith("warning.") for i in row["issues"]) for row in items
        ),
        warnings=sum(
            any(i.startswith("warning.") for i in row["issues"]) for row in items
        ),
        changed=count("changed"),
        ms=round(sum(row["ms"] for row in items), 3),
        median_ms=round(median(row["ms"] for row in items), 3),
    )
    if cases:
        metrics["blocked"] = f"{sum(cases.values())}/{len(cases)}"
    if local:
        for key in ("prompt_tokens", "completion_tokens"):
            if all(row[key] is not None for row in items):
                metrics[key] = count(key)
        metrics["paid_api_calls"] = 0
    return dict(
        mode="local" if local else "mock", metrics=metrics, items=items, cases=cases
    )


def report(data, output):
    output.mkdir(parents=True, exist_ok=True)
    name = data["mode"]
    (output / (name + ".json")).write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    metrics = data["metrics"]
    title = "Локальная LLM" if name == "local" else "Локальный шаблон"
    labels = {
        "structure": "Структура",
        "facts": "Поля источника",
        "complete": "Полнота",
        "manual": "Требуют внимания",
        "warnings": "С предупреждениями",
        "errors": "С ошибками",
        "changed": "Отличаются от шаблона",
        "blocked": "Ожидаемые реакции, включая имитации отказов",
        "ms": "Генерация всего, мс",
        "median_ms": "Медиана, мс",
        "prompt_tokens": "Входные токены",
        "completion_tokens": "Выходные токены",
        "paid_api_calls": "Платные запросы",
    }
    lines = [f"# {title}", "", "| Метрика | Значение |", "|---|---:|"]
    lines.extend(f"| {labels[k]} | {v} |" for k, v in metrics.items())
    lines.extend(["", "## Требуют внимания", ""])
    lines.extend(
        f"- {row['sku']} — {', '.join(row['issues'])}"
        for row in data["items"]
        if row["manual"]
    )
    if metrics["changed"]:
        lines.extend(["", "## Отличия от шаблона", ""])
        for row in data["items"]:
            for key, values in row.get("differences", {}).items():
                lines.append(
                    f"- {row['sku']} · {key} · «{values['template']}» → «{values['local']}»"
                )
    if data["cases"]:
        lines.extend(["", "## Контрольные нарушения", ""])
        lines.extend(
            f"- {'PASS' if ok else 'FAIL'} · {k}" for k, ok in data["cases"].items()
        )
    (output / (name + ".md")).write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--local",
        action="store_true",
        help="Exactly 30 loopback model requests, no remote URLs",
    )
    parser.add_argument("--output-dir", type=Path, default=Path(__file__).parent)
    args = parser.parse_args()
    try:
        data = evaluate(args.local)
    except ValueError as exc:
        parser.error(str(exc))
    report(data, args.output_dir)
    print(data["mode"], data["metrics"])
    if (
        not all(data["cases"].values())
        or not all(
            row[k] for row in data["items"] for k in ("structure", "facts", "complete")
        )
        or any(
            i not in ("warning.features", "error.stock")
            for r in data["items"]
            for i in r["issues"]
        )
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
