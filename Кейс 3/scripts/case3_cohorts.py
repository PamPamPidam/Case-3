"""Кейс 3: когорты регистрации и путь до первой оплаты.

users.created_at в MSK, orders.created_at в UTC (переводим в MSK).
Пишет data/cohorts.csv.

Запуск:
    python case3_cohorts.py --zip C:\\path\\db.zip --out ..\\data
"""

import argparse
import os
from collections import Counter, defaultdict

from case3_common import month_key, parse_dt, table_rows, to_float, write_csv


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", required=True)
    ap.add_argument("--out", default=os.path.join("..", "data"))
    args = ap.parse_args()

    cohort = {}
    trial_flag = {}
    for row in table_rows(args.zip, "users"):
        dt = parse_dt(row["created_at"], tz="MSK")
        if dt is None:
            continue
        cohort[row["id"]] = month_key(dt)
        trial_flag[row["id"]] = 1 if row["trial_used_at"].strip() else 0

    first_paid = {}
    trial_orders = Counter()
    for row in table_rows(args.zip, "orders"):
        user_id = row["user_id"]
        if row["trial"] == "t":
            trial_orders[user_id] += 1
            continue
        if row["status"] != "paid" or to_float(row["amount"]) <= 0:
            continue
        dt = parse_dt(row["created_at"], tz="UTC")
        if dt is None:
            continue
        current = first_paid.get(user_id)
        if current is None or dt < current:
            first_paid[user_id] = dt

    users_by_cohort = Counter()
    buyers_by_cohort = Counter()
    trial_users_by_cohort = Counter()
    trial_buyers_by_cohort = Counter()
    for user_id, month in cohort.items():
        users_by_cohort[month] += 1
        has_trial = trial_flag[user_id] == 1 or trial_orders.get(user_id, 0) > 0
        if has_trial:
            trial_users_by_cohort[month] += 1
        if user_id in first_paid:
            buyers_by_cohort[month] += 1
            if has_trial:
                trial_buyers_by_cohort[month] += 1

    rows = []
    for month in sorted(users_by_cohort):
        users = users_by_cohort[month]
        buyers = buyers_by_cohort[month]
        trials = trial_users_by_cohort[month]
        trial_buyers = trial_buyers_by_cohort[month]
        rows.append([
            month, users, buyers, round(buyers * 100.0 / users, 2),
            trials, trial_buyers, round(trial_buyers * 100.0 / trials, 1) if trials else 0.0,
        ])

    os.makedirs(args.out, exist_ok=True)
    out = os.path.join(args.out, "cohorts.csv")
    write_csv(out, ["cohort", "users", "buyers", "conv_pct", "trial_users",
                    "trial_buyers", "trial_conv_pct"], rows)
    print(f"cohorts={len(rows)} users={len(cohort)} buyers={len(first_paid)}")
    print(f"written {out}")


if __name__ == "__main__":
    main()
