"""Кейс 3: почему заказы не превращаются в оплату.

Читает orders, transactions, payment_providers из db.zip и пишет
data/payment_reasons.csv. Время приводится к MSK (orders.created_at в UTC).

Запуск:
    python case3_payments.py --zip C:\\path\\db.zip --out ..\\data
"""

import argparse
import os
from collections import Counter, defaultdict

from case3_common import parse_dt, table_rows, to_float, write_csv, month_key


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", required=True, help="путь к db.zip")
    ap.add_argument("--out", default=os.path.join("..", "data"))
    args = ap.parse_args()

    providers = {}
    for row in table_rows(args.zip, "payment_providers"):
        providers[row["id"]] = row["name"]

    total = Counter()
    provider_total = Counter()
    provider_paid = Counter()
    provider_users = defaultdict(set)
    month_total = Counter()
    month_paid = Counter()
    status_users = defaultdict(set)
    fail_amounts = Counter()
    failed_users = set()
    paid_users = set()
    first_fail_month = Counter()
    first_fail_month_paid = Counter()
    users_first_fail_month = {}

    for row in table_rows(args.zip, "orders"):
        status = row["status"]
        user_id = row["user_id"]
        pid = row["provider_id"] or "unknown"
        dt = parse_dt(row["created_at"], tz="UTC")
        total[status] += 1
        status_users[status].add(user_id)
        provider_total[pid] += 1
        provider_users[pid].add(user_id)
        if status == "paid":
            provider_paid[pid] += 1
            if row["trial"] != "t" and to_float(row["amount"]) > 0:
                paid_users.add(user_id)
        if status == "failed":
            failed_users.add(user_id)
            fail_amounts[row["amount"]] += 1
            if dt and user_id not in users_first_fail_month:
                users_first_fail_month[user_id] = month_key(dt)
        if dt:
            month_total[month_key(dt)] += 1
            if status == "paid":
                month_paid[month_key(dt)] += 1

    for user_id, month in users_first_fail_month.items():
        first_fail_month[month] += 1
        if user_id in paid_users:
            first_fail_month_paid[month] += 1

    paid_after_fail = len(failed_users & paid_users)
    orders_total = sum(total.values())

    rows = []
    for pid in sorted(provider_total, key=lambda p: -provider_total[p]):
        name = providers.get(pid, f"provider_{pid}")
        rows.append([
            "provider_success", name, provider_total[pid], len(provider_users[pid]),
            round(provider_paid[pid] * 100.0 / provider_total[pid], 1),
        ])
    for status in ("paid", "failed", "pending"):
        rows.append([
            "order_status", status, total[status], len(status_users[status]),
            round(total[status] * 100.0 / orders_total, 1),
        ])
    for month in sorted(month_total):
        rows.append([
            "month_success", month, month_total[month], "",
            round(month_paid[month] * 100.0 / month_total[month], 1),
        ])
    rows.append([
        "retry_after_failure", "оплатили позже", paid_after_fail, len(failed_users),
        round(paid_after_fail * 100.0 / len(failed_users), 1),
    ])
    rows.append([
        "retry_after_failure", "не оплатили", len(failed_users) - paid_after_fail, len(failed_users),
        round((len(failed_users) - paid_after_fail) * 100.0 / len(failed_users), 1),
    ])
    for amount, count in fail_amounts.most_common(8):
        rows.append([
            "failed_amount", amount, count, "",
            round(count * 100.0 / total["failed"], 1),
        ])

    os.makedirs(args.out, exist_ok=True)
    out_path = os.path.join(args.out, "payment_reasons.csv")
    write_csv(out_path, ["metric", "value", "orders", "users", "share_pct"], rows)
    print(f"orders={orders_total} paid={total['paid']} failed={total['failed']} pending={total['pending']}")
    print(f"failed users={len(failed_users)} paid later={paid_after_fail} "
          f"({paid_after_fail * 100.0 / len(failed_users):.1f}%)")
    print(f"written {out_path} rows={len(rows)}")


if __name__ == "__main__":
    main()
