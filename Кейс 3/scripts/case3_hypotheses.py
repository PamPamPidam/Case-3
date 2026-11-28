"""Кейс 3: сводная таблица гипотез с вердиктами.

Читает уже посчитанные CSV из data/ и применяет заранее заданные пороги.
Пороги описаны в отчёте, чтобы вердикт можно было проверить вручную.

Пишет data/hypotheses.csv.

Запуск:
    python case3_hypotheses.py --data ..\\data
"""

import argparse
import csv
import os


def read_csv(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def num(value):
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.path.join("..", "data"))
    args = ap.parse_args()

    cohorts = read_csv(os.path.join(args.data, "cohorts.csv"))
    payments = read_csv(os.path.join(args.data, "payment_reasons.csv"))
    traffic = read_csv(os.path.join(args.data, "traffic_limits.csv"))
    multi = read_csv(os.path.join(args.data, "multiaccount.csv"))
    incidents = read_csv(os.path.join(args.data, "incident_patterns.csv"))

    users = sum(int(row["users"]) for row in cohorts)
    buyers = sum(int(row["buyers"]) for row in cohorts)
    trials = sum(int(row["trial_users"]) for row in cohorts)
    trial_buyers = sum(int(row["trial_buyers"]) for row in cohorts)
    conv_all = buyers * 100.0 / users if users else 0.0
    conv_trial = trial_buyers * 100.0 / trials if trials else 0.0

    status = {row["value"]: int(row["orders"]) for row in payments if row["metric"] == "order_status"}
    orders_total = sum(status.values())
    fail_share = status.get("failed", 0) * 100.0 / orders_total if orders_total else 0.0
    retry = {row["value"]: row for row in payments if row["metric"] == "retry_after_failure"}
    retry_paid = num(retry.get("оплатили позже", {}).get("share_pct", 0))

    demand = {row["metric"]: row for row in traffic if row["section"] == "demand"}
    days_total = int(demand.get("активных дней бесплатных пользователей", {}).get("value", 0) or 0)
    days_ads = int(demand.get("дней с показом рекламы", {}).get("value", 0) or 0)
    share_days_ads = days_ads * 100.0 / days_total if days_total else 0.0
    monthly = {row["metric"]: row for row in traffic if row["section"] == "monthly"}
    over_month = num(monthly.get("выше 15 ГБ за месяц", {}).get("share_pct", 0))

    multi_map = {row["signal"]: row for row in multi}
    shared_share = num(multi_map.get("shared_accounts", {}).get("share_pct", 0))
    repeat_trial_accounts = int(multi_map.get("repeat_trial_accounts", {}).get("accounts", 0) or 0)
    chains = int(multi_map.get("chains", {}).get("accounts", 0) or 0)

    err_total = sum(int(row["lines"]) for row in incidents) or 1
    err_dns = sum(int(row["lines"]) for row in incidents if "DNS" in row["pattern"])
    dns_share = err_dns * 100.0 / err_total

    rows = [
        [1,
         "Пользователи заводят новые аккаунты, чтобы повторно получать триал",
         "подтверждается частично" if (shared_share > 1 or repeat_trial_accounts > 0) else "не подтверждается",
         f"аккаунтов на общих UUID-устройствах: {multi_map.get('shared_accounts', {}).get('accounts', '')} "
         f"({shared_share}%); аккаунтов с повторным триалом на устройстве: {repeat_trial_accounts}; "
         f"цепочек <=10 дней: {chains}",
         "multiaccount.csv"],
        [2,
         "Дневной лимит 500 МБ не соответствует реальному потреблению",
         "подтверждается" if 5 <= share_days_ads <= 50 else "не подтверждается",
         f"дней с упором в лимит: {days_ads} из {days_total} ({share_days_ads:.1f}%); "
         f"медиана дневного потребления по логам: "
         f"{next((r['value'] for r in traffic if r['metric'] == 'медиана дневного потребления, МБ'), '')} МБ",
         "traffic_limits.csv, traffic_rows.csv"],
        [3,
         "Месячный лимит 15 ГБ не влияет на большинство пользователей",
         "подтверждается" if over_month < 5 else "не подтверждается",
         f"пользователей-месяцев выше 15 ГБ: {over_month}%",
         "traffic_limits.csv"],
        [4,
         "Основной путь к оплате - триал, оплата происходит сразу после его конца",
         "подтверждается" if conv_trial > conv_all * 2 else "не подтверждается",
         f"конверсия триала {conv_trial:.1f}% против {conv_all:.2f}% по всей базе; "
         f"триалов {trials}, из них купили {trial_buyers}",
         "cohorts.csv, payment_reasons.csv"],
        [5,
         "Платежный шлюз теряет значимую часть заказов",
         "подтверждается" if fail_share > 30 else "не подтверждается",
         f"неуспешных заказов {status.get('failed', 0)} из {orders_total} ({fail_share:.1f}%); "
         f"из пользователей со сбоем позже оплатили {retry_paid:.1f}%",
         "payment_reasons.csv"],
        [6,
         "Типовые инциденты вызваны DNS-сбоями в клиенте, а не отказом серверов",
         "подтверждается" if dns_share > 50 else "не подтверждается",
         f"доля DNS-строк в ошибках {dns_share:.1f}%",
         "incident_patterns.csv"],
    ]

    os.makedirs(args.data, exist_ok=True)
    out = os.path.join(args.data, "hypotheses.csv")
    with open(out, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, delimiter=",", lineterminator="\n")
        writer.writerow(["id", "hypothesis", "verdict", "key_numbers", "evidence_files"])
        writer.writerows(rows)
    print(f"users={users} buyers={buyers} trials={trials} trial_buyers={trial_buyers}")
    print(f"fail_share={fail_share:.1f}% days_with_ads={share_days_ads:.1f}% dns_share={dns_share:.1f}%")
    print(f"written {out} rows={len(rows)}")


if __name__ == "__main__":
    main()
