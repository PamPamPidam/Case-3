"""Кейс 3: реальное потребление трафика против лимитов 500 МБ и 15 ГБ.

Источники:
- adv_view_history: каждый показ рекламы = пользователь уперся в дневной лимит
  и продлил его (в клиентских логах шаг продления равен 200 МБ);
- user_connection_logs_*.csv: активные дни бесплатных пользователей
  (подключение без действующей подписки);
- logs.zip: строки "Traffic info changed: <лимит> bytes limit, <потрачено> bytes used".

Пишет:
- data/traffic_limits.csv   (пороги, сценарии, месячный лимит, замеры из логов)
- data/traffic_rows.csv     (user_id, ts, limit_bytes, used_bytes, без персональных данных)
- data/incident_patterns.csv(классы ошибок из логов инцидентов)

Запуск:
    python case3_traffic.py --zip C:\\path\\db.zip --out ..\\data
"""

import argparse
import csv
import io
import os
import re
import tempfile
import zipfile
from collections import Counter, defaultdict
from datetime import date

from case3_common import CONNECTION_LOGS, parse_dt, write_csv

BASE_LIMIT_MB = 500
AD_STEP_MB = 200
MONTH_LIMIT_MB = 15000
DAY_BASE = 730000

TRAFFIC_RE = re.compile(r"Traffic info changed:\s*(\S+)\s*bytes limit,\s*(\d+)\s*bytes used")
TS_RE = re.compile(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})")


def pack_day(user_id, dt):
    """user_id и порядковый номер дня упакованы в целое: так ключ занимает мало памяти."""
    return int(user_id) * 1000000 + (dt.date().toordinal() - DAY_BASE)


def read_adv(zip_path):
    """user-day -> число показов рекламы."""
    counts = Counter()
    zf = zipfile.ZipFile(zip_path)
    try:
        with zf.open("db/adv_view_history.csv") as raw:
            with io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace", newline="") as txt:
                reader = csv.reader(txt, delimiter=";")
                for row in reader:
                    if len(row) < 3:
                        continue
                    dt = parse_dt(row[2], tz="MSK")
                    if dt is None:
                        continue
                    counts[pack_day(row[1], dt)] += 1
    finally:
        zf.close()
    return counts


def read_free_days(zip_path):
    """Множество user-day, где было подключение без подписки."""
    days = set()
    for member in CONNECTION_LOGS:
        try:
            zf = zipfile.ZipFile(zip_path)
            raw = zf.open(member)
        except KeyError:
            continue
        with raw:
            with io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace", newline="") as txt:
                reader = csv.reader(txt, delimiter=";")
                header = next(reader)
                i_user = header.index("user_id")
                i_sub = header.index("subscribe_id")
                i_ts = header.index("created_at")
                for row in reader:
                    if len(row) <= max(i_user, i_sub, i_ts):
                        continue
                    if row[i_sub].strip():
                        continue
                    dt = parse_dt(row[i_ts], tz="MSK")
                    if dt is None:
                        continue
                    days.add(pack_day(row[i_user], dt))
        zf.close()
    return days


def extract_logs(zip_path, enabled=True):
    """Распаковывает logs.zip из db.zip во временный файл (кешируется)."""
    if not enabled:
        return None
    target = os.path.join(tempfile.gettempdir(), "pipster_logs.zip")
    if os.path.exists(target) and os.path.getsize(target) > 1_000_000_000:
        return target
    zf = zipfile.ZipFile(zip_path)
    try:
        with zf.open("db/logs.zip") as src, open(target, "wb") as dst:
            while True:
                chunk = src.read(8 * 1024 * 1024)
                if not chunk:
                    break
                dst.write(chunk)
    finally:
        zf.close()
    return target


def classify_error(message):
    low = message.lower()
    if "cannot find the pending request" in low:
        return "DNS: гонка запросов (pending request)"
    if "failed to retrieve response" in low and "deadline exceeded" in low:
        return "DNS-over-HTTPS: таймаут"
    if "failed to retrieve response" in low and "closed pipe" in low:
        return "DNS-over-HTTPS: обрыв канала"
    if "failed to retrieve response" in low:
        return "DNS-over-HTTPS: прочие сбои"
    if "connection was refused" in low:
        return "TUN: соединение отклонено"
    if "connection reset by peer" in low:
        return "TUN: сброс соединения"
    if "eof" in low:
        return "Сеть: EOF"
    return "Прочие ошибки"


def read_logs(logs_path):
    """Возвращает строки трафика и статистику классов ошибок."""
    traffic = []
    seen = set()
    err_lines = Counter()
    err_users = defaultdict(set)
    users_total = 0
    zf = zipfile.ZipFile(logs_path)
    for info in zf.infolist():
        if not info.filename.endswith(".zip"):
            continue
        user_id = info.filename.split("/")[1]
        users_total += 1
        try:
            inner = zipfile.ZipFile(io.BytesIO(zf.read(info.filename)))
        except Exception:
            continue
        for item in inner.infolist():
            if item.file_size == 0 or item.file_size > 20_000_000:
                continue
            try:
                text = inner.read(item).decode("utf-8", errors="replace")
            except Exception:
                continue
            is_error_log = item.filename.strip().endswith("vpn_error_log.txt")
            for line in text.splitlines():
                if is_error_log:
                    if "[Error]" in line or "[Warning]" in line:
                        message = line.split("] ", 1)[-1]
                        err_lines[classify_error(message)] += 1
                        err_users[classify_error(message)].add(user_id)
                    continue
                if "Traffic info changed" not in line:
                    continue
                match = TRAFFIC_RE.search(line)
                if not match:
                    continue
                limit_raw, used_raw = match.group(1), match.group(2)
                ts_match = TS_RE.search(line)
                ts = f"{ts_match.group(1)} {ts_match.group(2)}" if ts_match else ""
                key = (user_id, ts, limit_raw, used_raw)
                if key in seen:
                    continue
                seen.add(key)
                traffic.append([user_id, ts, limit_raw, used_raw])
    return traffic, err_lines, err_users, users_total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", required=True)
    ap.add_argument("--out", default=os.path.join("..", "data"))
    ap.add_argument("--no-logs", action="store_true",
                    help="не распаковывать logs.zip: быстро посчитать только серверные таблицы")
    args = ap.parse_args()

    ads = read_adv(args.zip)
    free_days = read_free_days(args.zip)
    shared = {day: ads[day] for day in ads if day in free_days}

    rows = []
    days_total = len(free_days)
    rows.append(["demand", "активных дней бесплатных пользователей", days_total, 100.0,
                 "подключения без подписки, 02-09.2026"])
    rows.append(["demand", "дней с показом рекламы", len(shared),
                 round(len(shared) * 100.0 / days_total, 1), "уперлись в дневной лимит"])

    for k in (1, 2, 3, 4, 5, 6, 7, 8, 10, 15, 20):
        over = sum(1 for n in shared.values() if n >= k)
        rows.append(["threshold", f"{BASE_LIMIT_MB + AD_STEP_MB * (k - 1)} МБ", over,
                     round(over * 100.0 / days_total, 1), "дней выше порога"])

    ads_total = sum(shared.values())
    for k in (0, 1, 2, 3, 4, 5, 7, 10):
        left = sum(max(n - k, 0) for n in shared.values())
        capped = sum(1 for n in shared.values() if n > k)
        rows.append(["scenario", f"{BASE_LIMIT_MB + AD_STEP_MB * k} МБ", left,
                     round(left * 100.0 / ads_total, 1),
                     f"дней с упором в лимит: {capped} ({capped * 100.0 / days_total:.1f}%)"])

    months = defaultdict(int)
    for day in free_days:
        n = shared.get(day, 0)
        user_id = day // 1000000
        day_number = DAY_BASE + day % 1000000
        limit = BASE_LIMIT_MB + AD_STEP_MB * n
        months[(user_id, date.fromordinal(day_number).strftime("%Y-%m"))] += limit
    over_month = sum(1 for value in months.values() if value > MONTH_LIMIT_MB)
    rows.append(["monthly", "пользователей-месяцев", len(months), 100.0, "по сумме дневных лимитов"])
    rows.append(["monthly", "выше 15 ГБ за месяц", over_month,
                 round(over_month * 100.0 / len(months), 2), "месячный лимит"])

    traffic = []
    err_lines = Counter()
    err_users = defaultdict(set)
    users_total = 0
    logs_path = extract_logs(args.zip, enabled=not args.no_logs)
    if logs_path and os.path.exists(logs_path):
        traffic, err_lines, err_users, users_total = read_logs(logs_path)
    else:
        rows.append(["logs", "замеров трафика", 0, 0.0, "только серверные таблицы, флаг --no-logs"])

    per_day = {}
    for user_id, ts, limit_raw, used_raw in traffic:
        if limit_raw in ("null", "None") or not ts:
            continue
        key = (user_id, ts[:10])
        used = int(used_raw) / 1_000_000
        if used > per_day.get(key, 0.0):
            per_day[key] = used
    used_values = sorted(per_day.values())
    if used_values:
        used_values.sort()
        def q(p):
            return used_values[int(p * (len(used_values) - 1))]
        rows.append(["logs", "замеров трафика", len(used_values), 100.0, "числовые лимиты"])
        rows.append(["logs", "медиана дневного потребления, МБ", round(q(0.5), 1), 50.0, ""])
        rows.append(["logs", "75-й процентиль, МБ", round(q(0.75), 1), 75.0, ""])
        rows.append(["logs", "90-й процентиль, МБ", round(q(0.9), 1), 90.0, ""])
        rows.append(["logs", "максимум, МБ", round(used_values[-1], 1), 100.0, ""])

    os.makedirs(args.out, exist_ok=True)
    write_csv(os.path.join(args.out, "traffic_limits.csv"),
              ["section", "metric", "value", "share_pct", "note"], rows)
    if traffic:
        write_csv(os.path.join(args.out, "traffic_rows.csv"),
                  ["user_id", "ts", "limit_bytes", "used_bytes"], traffic)

    total_lines = sum(err_lines.values()) or 1
    inc = [[name, len(err_users[name]), count, round(count * 100.0 / total_lines, 1)]
           for name, count in err_lines.most_common()]
    if err_lines:
        write_csv(os.path.join(args.out, "incident_patterns.csv"),
                  ["pattern", "users", "lines", "share_lines_pct"], inc)

    print(f"free user-days={days_total} days_with_ads={len(shared)} "
          f"({len(shared) * 100.0 / days_total:.1f}%)")
    print(f"user-months={len(months)} over 15GB={over_month}")
    print(f"traffic rows={len(traffic)} logs users={users_total} error lines={total_lines}")
    print(f"written traffic_limits.csv, traffic_rows.csv, incident_patterns.csv -> {args.out}")


if __name__ == "__main__":
    main()
