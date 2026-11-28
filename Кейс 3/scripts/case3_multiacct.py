"""Кейс 3: признаки нескольких аккаунтов на одном устройстве.

Прямого признака "это тот же человек" в выгрузке нет. Связываем аккаунты по
UUID-идентификатору устройства (devices.device_identifier) и по цепочке
"новый аккаунт на том же устройстве в течение 10 дней после конца триала".

users.created_at и users.trial_used_at в MSK, orders.created_at в UTC
(переводим в MSK).

Пишет data/multiaccount.csv.

Запуск:
    python case3_multiacct.py --zip C:\\path\\db.zip --out ..\\data
"""

import argparse
import os
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from case3_common import parse_dt, table_rows, write_csv


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", required=True)
    ap.add_argument("--out", default=os.path.join("..", "data"))
    args = ap.parse_args()

    devices = defaultdict(set)
    for row in table_rows(args.zip, "devices"):
        did = row["device_identifier"].strip()
        if len(did) < 32:
            continue
        devices[did].add(row["user_id"])

    uuid_accounts = set()
    for users in devices.values():
        uuid_accounts |= users

    registered = {}
    trial_start = {}
    for row in table_rows(args.zip, "users"):
        user_id = row["id"]
        registered[user_id] = parse_dt(row["created_at"], tz="MSK")
        start = parse_dt(row["trial_used_at"], tz="MSK")
        if start is not None:
            trial_start[user_id] = start

    trial_orders = Counter()
    for row in table_rows(args.zip, "orders"):
        if row["trial"] != "t":
            continue
        user_id = row["user_id"]
        trial_orders[user_id] += 1
        start = parse_dt(row["created_at"], tz="UTC")
        if start is not None:
            current = trial_start.get(user_id)
            if current is None or start < current:
                trial_start[user_id] = start

    multi_dids = {did: users for did, users in devices.items() if len(users) > 1}
    multi_accounts = set()
    for users in multi_dids.values():
        multi_accounts |= users

    repeat_trial_dids = 0
    repeat_trial_accounts = 0
    chains = 0
    chain_dids = 0

    for did, users in devices.items():
        ordered = sorted(users, key=lambda u: registered.get(u) or datetime.min)
        trial_users = [u for u in ordered if u in trial_start]
        if len(trial_users) > 1:
            repeat_trial_dids += 1
            repeat_trial_accounts += len(trial_users)
        did_chain = False
        for previous, current in zip(ordered, ordered[1:]):
            start = trial_start.get(previous)
            reg = registered.get(current)
            if start is None or reg is None:
                continue
            if start < reg <= start + timedelta(days=10):
                chains += 1
                did_chain = True
        if did_chain:
            chain_dids += 1

    repeat_orders_accounts = sum(1 for count in trial_orders.values() if count > 1)
    total_users = len(registered) or 1

    rows = [
        ["uuid_devices", "уникальных UUID-устройств", len(devices), "",
         "идентификаторы короче 32 символов отброшены: это версии Android"],
        ["uuid_accounts", "аккаунтов с UUID-устройством", len(uuid_accounts),
         round(len(uuid_accounts) * 100.0 / total_users, 1), "от всех пользователей"],
        ["shared_devices", "устройств с 2 и более аккаунтами", len(multi_dids),
         round(len(multi_dids) * 100.0 / len(devices), 1), "от UUID-устройств"],
        ["shared_accounts", "аккаунтов на общих устройствах", len(multi_accounts),
         round(len(multi_accounts) * 100.0 / total_users, 1), "от всех пользователей"],
        ["repeat_trial_devices", "устройств с повторным триалом", repeat_trial_dids,
         round(repeat_trial_dids * 100.0 / len(devices), 2), "два и более триала на устройстве"],
        ["repeat_trial_accounts", "аккаунтов с повторным триалом на устройстве", repeat_trial_accounts,
         round(repeat_trial_accounts * 100.0 / total_users, 2), "от всех пользователей"],
        ["repeat_trial_orders", "аккаунтов с 2 и более заказами-триалами", repeat_orders_accounts,
         round(repeat_orders_accounts * 100.0 / total_users, 2), "по orders.trial"],
        ["chains", "цепочек: новый аккаунт за 10 дней после триала", chains,
         round(chains * 100.0 / total_users, 3), f"на {chain_dids} устройствах"],
    ]

    os.makedirs(args.out, exist_ok=True)
    out = os.path.join(args.out, "multiaccount.csv")
    write_csv(out, ["signal", "metric", "accounts", "share_pct", "note"], rows)
    print(f"uuid devices={len(devices)} accounts={len(uuid_accounts)} "
          f"multi_devices={len(multi_dids)} multi_accounts={len(multi_accounts)}")
    print(f"repeat trial devices={repeat_trial_dids} accounts={repeat_trial_accounts} chains={chains}")
    print(f"written {out}")


if __name__ == "__main__":
    main()
