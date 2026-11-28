"""Кейс 3: структура проданных подписок и тарифов.

subscribe.created_at и orders.created_at в UTC (переводим в MSK).
Пишет data/product_mix.csv в разрезе "тариф + период" и итоговыми строками
по тарифу (period = "все периоды").

Запуск:
    python case3_product_mix.py --zip C:\\path\\db.zip --out ..\\data
"""

import argparse
import os
from collections import Counter

from case3_common import table_rows, to_float, write_csv


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", required=True)
    ap.add_argument("--out", default=os.path.join("..", "data"))
    args = ap.parse_args()

    plan_name = {}
    for row in table_rows(args.zip, "product"):
        plan_name[row["id"]] = row["name"]

    period_name = {}
    for row in table_rows(args.zip, "product_periods"):
        period_name[row["id"]] = row["name"]

    subs_by_plan = Counter()
    for row in table_rows(args.zip, "subscribe"):
        subs_by_plan[row["product_id"]] += 1

    orders = Counter()
    revenue = Counter()
    for row in table_rows(args.zip, "orders"):
        if row["status"] != "paid" or row["trial"] == "t":
            continue
        amount = to_float(row["amount"])
        if amount <= 0:
            continue
        key = (row["product_id"], row["period_id"])
        orders[key] += 1
        revenue[key] += amount

    orders_by_plan = Counter()
    revenue_by_plan = Counter()
    for (product_id, period_id), count in orders.items():
        orders_by_plan[product_id] += count
        revenue_by_plan[product_id] += revenue[(product_id, period_id)]

    subs_total = sum(subs_by_plan.values()) or 1
    orders_total = sum(orders.values()) or 1

    rows = []
    for product_id in sorted(subs_by_plan, key=lambda p: -subs_by_plan[p]):
        rows.append([
            plan_name.get(product_id, product_id), "все периоды",
            orders_by_plan.get(product_id, 0), subs_by_plan[product_id],
            round(revenue_by_plan.get(product_id, 0.0), 2),
            round(subs_by_plan[product_id] * 100.0 / subs_total, 1),
        ])
    for (product_id, period_id), count in sorted(orders.items(), key=lambda x: -x[1]):
        rows.append([
            plan_name.get(product_id, product_id), period_name.get(period_id, period_id or "не указан"),
            count, "", round(revenue[(product_id, period_id)], 2),
            round(count * 100.0 / orders_total, 1),
        ])

    os.makedirs(args.out, exist_ok=True)
    out = os.path.join(args.out, "product_mix.csv")
    write_csv(out, ["plan", "period", "orders", "subs", "revenue_rub", "share_pct"], rows)
    print(f"subscriptions={subs_total} paid_orders={orders_total} rows={len(rows)}")
    print(f"written {out}")


if __name__ == "__main__":
    main()
