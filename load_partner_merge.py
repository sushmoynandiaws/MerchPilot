"""Run a synthetic Management benchmark on an isolated SQLite database."""

import argparse
import json
import os
import statistics
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from fastapi.testclient import TestClient
from sqlalchemy import create_engine

import app
import office
import store
from domain import NewOrder, new_order, now, today


def seed(size):
    buyer, alias, factory = "Load Buyer", "Load Buyer Legacy", "Load Factory"
    with store.engine.begin() as conn:
        partners = {}
        for kind, name in (("Buyer", buyer), ("Buyer", alias), ("Factory", factory)):
            partners[name] = conn.execute(
                store.partners.insert().values(kind=kind, name=name, contact="")
            ).inserted_primary_key[0]
        lines = [
            {
                "style": f"Style {i}",
                "color": "Blue",
                "qty": 100,
                "sizes": {"S": 100},
                "currency": "USD",
                "price": "5",
                "pack": "0.1",
                "delivery": today(30),
            }
            for i in range(2)
        ]
        for start in range(1, size + 1, 400):
            orders, events = [], []
            for oid in range(start, min(start + 400, size + 1)):
                ref = f"LOAD-{oid:06}"
                name = alias if oid % 2 else buyer
                body = new_order(
                    NewOrder(
                        ref=ref,
                        buyer=name,
                        factory=factory,
                        owner="Load owner",
                        date=today(),
                        text="Synthetic workbook",
                        lines=lines,
                    ),
                    "Load",
                )
                orders.append(
                    {
                        "id": oid,
                        "buyer_key": name.casefold(),
                        "po_key": ref.casefold(),
                        "version": 3,
                        "body": body,
                    }
                )
                for i in range(2):
                    events.append(
                        {
                            "oid": oid,
                            "version": i + 2,
                            "at": now(),
                            "actor": "Load",
                            "action": "production",
                            "line": i,
                            "reason": "Synthetic event",
                            "before": dict.fromkeys(
                                (
                                    "Cutting",
                                    "Sewing",
                                    "Finishing",
                                    "Packing",
                                    "Shipped",
                                ),
                                0,
                            ),
                            "after": {
                                "Cutting": 0,
                                "Sewing": 0,
                                "Finishing": 0,
                                "Packing": 0,
                                "Shipped": 0,
                            },
                        }
                    )
            conn.execute(store.orders.insert(), orders)
            conn.execute(store.events.insert(), events)
    return partners


def profile(client, jobs, workers):
    def request(job):
        path, expected, kwargs = job
        start = perf_counter()
        result = client.post(path, **kwargs)
        duration = (perf_counter() - start) * 1000
        assert result.status_code == 200, (path, result.status_code, result.text[:200])
        body = result.json()
        assert len(body["rows"]) == expected, (path, len(body["rows"]), expected)
        if path.endswith("preview"):
            assert all(r["Status"] == "Matched" and r["Order ID"] for r in body["rows"])
        if path.endswith("report"):
            assert set(map(tuple, body["links"])) == {
                (oid, line) for oid in kwargs["json"]["ids"] for line in (0, 1)
            }
        return path, duration

    with ThreadPoolExecutor(max_workers=workers) as pool:
        measurements = list(pool.map(request, jobs))
    result = {}
    for path in dict(measurements):
        times = sorted(ms for name, ms in measurements if name == path)
        result[path] = {
            "requests": len(times),
            "p50_ms": round(statistics.median(times), 1),
            "p95_ms": round(
                statistics.quantiles(times, n=100, method="inclusive")[94], 1
            ),
            "max_ms": round(max(times), 1),
        }
    return result


def run(size, workers):
    os.environ["SEED_DEMO"] = "1"
    os.environ.pop("MERCH_PRODUCTION", None)
    with TemporaryDirectory(prefix="merchpartner-load-") as folder:
        store.engine = create_engine(
            "sqlite:///" + (Path(folder) / "load.db").as_posix(),
            connect_args={"timeout": 30},
        )
        try:
            with store.engine.connect() as c:
                c.exec_driver_sql("PRAGMA journal_mode=WAL")
            store.meta.create_all(store.engine)
            app.passwords = {}
            partners = seed(size)
            template = office.workbook(
                {
                    "Orders": [
                        {
                            "Buyer": "Load Buyer Legacy" if oid % 2 else "Load Buyer",
                            "PO": f"LOAD-{oid:06}",
                            "Factory": "Load Factory",
                            "Owner": "Load owner",
                            "Style": "Style 0",
                            "Colour": "Blue",
                            "Quantity": 100,
                            "Unit price": 5,
                            "Currency": "USD",
                            "Delivery": today(30),
                            "Sizes": "S:100",
                            "Packaging": 0.1,
                            "GSM": None,
                            "Line total": 510,
                        }
                        for oid in range(1, 1001)
                    ]
                }
            )
            jobs = [
                job
                for _ in range(12)
                for job in (
                    (
                        "/api/report",
                        400,
                        {
                            "json": {
                                "ids": list(range(1, 201)),
                                "end": today(),
                                "format": "json",
                                "view": "Production movements",
                            }
                        },
                    ),
                    (
                        "/api/excel/preview",
                        1000,
                        {"files": {"file": ("load.xlsx", template)}},
                    ),
                )
            ]
            with TestClient(app.app, headers={"x-merchpilot": "1"}) as client:
                assert client.post("/api/login", json={"role": "reviewer"}).is_success
                before = profile(client, jobs, workers)
                source = partners["Load Buyer Legacy"]
                body = {
                    "target": partners["Load Buyer"],
                    "source_version": 0,
                    "target_version": 0,
                    "reason": "Synthetic merge",
                }
                start = perf_counter()
                merged = client.post(f"/api/partners/{source}/merge/commit", json=body)
                elapsed = (perf_counter() - start) * 1000
                assert merged.is_success, merged.text
                assert merged.json()["orders"] == (size + 1) // 2
                after = profile(client, jobs, workers)
                start = perf_counter()
                snapshot = client.get("/api/data")
                data_ms = (perf_counter() - start) * 1000
                assert snapshot.is_success
                rows = snapshot.json()["orders"]
                assert (
                    len(rows) == size
                    and sum(r.get("buyer_master") == "Load Buyer" for r in rows)
                    == (size + 1) // 2
                )
                return {
                    "orders": size,
                    "lines": 2 * size,
                    "production_events": 2 * size,
                    "workers": workers,
                    "before": before,
                    "after": after,
                    "merge_ms": round(elapsed, 1),
                    "workspace_ms": round(data_ms, 1),
                    "workspace_bytes": len(snapshot.content),
                    "failed_requests": 0,
                }
        finally:
            store.engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--orders", type=int, default=10000)
    parser.add_argument("--workers", type=int, default=8)
    options = parser.parse_args()
    if options.orders < 1000 or not 1 <= options.workers <= 16:
        parser.error("Use at least 1,000 orders and 1–16 workers")
    print(json.dumps(run(options.orders, options.workers), indent=2))
