"""A repeatable, isolated SQLite pagination check. Times exclude browser and HTTP."""

import json
import statistics
import tempfile
import time
from pathlib import Path

from retail.codec import dump
from retail.intake import FIX
from retail.orchestrator import run


def seed(db):
    first = json.loads((FIX / "home.json").read_text(encoding="utf-8"))[0]
    revision = 0
    for part in range(10):
        items = []
        for i in range(500):
            key = f"B{part:02d}-{i:03d}"
            items.append(
                dict(first, sku=key, name="Шарф " + key, supplier=f"Фирма {i % 13:02d}")
            )
        data = run(
            db,
            dict(action="import", revision=revision, view="overview", raw=dump(items)),
        )
        revision = data["revision"]
    return data["counts"]["imported"]


def measure(db, args, expected, collection):
    times = []
    for _ in range(11):
        start = time.perf_counter()
        response = run(db, dict(action="read", **args))
        payload = dump(response).encode()
        times.append(1000 * (time.perf_counter() - start))
        if (
            response["pagination"]["total"] != expected
            or len(response[collection]) != args["page_size"]
            or b'"raw":' in payload
        ):
            raise AssertionError("Unexpected pagination result")
    return dict(
        **args,
        total=expected,
        bytes=len(payload),
        median_ms=round(statistics.median(times), 2),
    )


def main():
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "benchmark.sqlite"
        if seed(db) != 5000:
            raise AssertionError("Expected 5000 unique offers")
        result = [
            measure(db, dict(view="items", page=100, page_size=25), 5000, "items"),
            measure(db, dict(view="items", q="шАрФ B09-4", page_size=6), 100, "items"),
            measure(db, dict(view="imports", page_size=5), 10, "imports"),
            measure(db, dict(view="events", page_size=6), 10, "events"),
        ]
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
