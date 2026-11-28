"""Общие функции для кейса 3.

Выгрузки Pipster лежат в db.zip без строки заголовков, поэтому имена колонок
берутся из db/db_structure/<таблица>.csv. Время приводится к Москве (MSK):

- orders.created_at, subscribe.created_at, transactions.created_at хранятся в UTC;
- users.created_at, sessions.created_at, логи подключений хранятся в MSK.

Для UTC-полей прибавляем 3 часа, для MSK оставляем как есть.
"""

import csv
import io
import re
import zipfile
from datetime import datetime, timedelta

MSK_SHIFT = timedelta(hours=3)

TABLES = {
    "users": "db/users.csv",
    "orders": "db/orders.csv",
    "transactions": "db/transactions.csv",
    "subscribe": "db/subscribe.csv",
    "devices": "db/devices.csv",
    "adv_view_history": "db/adv_view_history.csv",
    "user_blocks": "db/user_blocks.csv",
    "product": "db/product.csv",
    "product_periods": "db/product_periods.csv",
    "payment_providers": "db/payment_providers.csv",
    "sessions": "db/sessions.csv",
    "saved_payment_methods": "db/saved_payment_methods.csv",
}

CONNECTION_LOGS = [
    "db/user_connection_logs_02_26.csv",
    "db/user_connection_logs_03_04_26.csv",
    "db/user_connection_logs_05_26.csv",
    "db/user_connection_logs_06_26.csv",
    "db/user_connection_logs_07_26.csv",
    "db/user_connection_logs_08_26.csv",
    "db/user_connection_logs_09_26.csv",
]


def structure_columns(zf, table):
    """Имена колонок из файла структуры: первая строка, разделитель ';'."""
    member = f"db/db_structure/{table}.csv"
    with zf.open(member) as raw:
        line = io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace").readline()
    return [part.strip() for part in line.rstrip("\n").split(";")]


def table_rows(zip_path, table, with_header=False):
    """Потоковое чтение таблицы из архива. Значения остаются строками."""
    zf = zipfile.ZipFile(zip_path)
    try:
        member = TABLES[table] if table in TABLES else table
        columns = None if with_header else structure_columns(zf, table if table in TABLES else table)
        with zf.open(member) as raw:
            with io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace", newline="") as txt:
                reader = csv.reader(txt, delimiter=";")
                if with_header:
                    columns = [c.strip() for c in next(reader)]
                for row in reader:
                    if not row:
                        continue
                    yield dict(zip(columns, row))
    finally:
        zf.close()


DT_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?\s*(Z|[+-]\d{2}(?::?\d{2})?)?$"
)


def parse_dt(value, tz="MSK"):
    """Строка времени -> datetime без пояса, приведённый к MSK.

    Понимает форматы с долями секунды и смещением: '2026-09-13 14:19:29.39+03',
    '2026-03-19T13:46:00.100123Z'. Поля с поясом сначала приводятся к UTC.
    """
    if not value:
        return None
    text = value.strip()
    if not text or text.startswith("0001-01-01"):
        return None
    match = DT_RE.match(text)
    if not match:
        return None
    year, month, day, hour, minute, second, frac, zone = match.groups()
    micro = int((frac or "0")[:6].ljust(6, "0"))
    dt = datetime(int(year), int(month), int(day), int(hour), int(minute), int(second), micro)
    offset_hours = None
    if zone:
        if zone == "Z":
            offset_hours = 0
        else:
            sign = 1 if zone[0] == "+" else -1
            clean = zone[1:].replace(":", "")
            hours = int(clean[:2])
            minutes = int(clean[2:4]) if len(clean) >= 4 else 0
            offset_hours = sign * (hours + minutes / 60.0)
    if offset_hours is not None:
        dt_utc = dt - timedelta(hours=offset_hours)
        return dt_utc + MSK_SHIFT
    if tz.upper() == "UTC":
        return dt + MSK_SHIFT
    return dt


def to_float(value):
    try:
        return float(str(value).replace(",", ".").replace('"', ""))
    except (TypeError, ValueError):
        return 0.0


def month_key(dt):
    return dt.strftime("%Y-%m")


def write_csv(path, header, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, delimiter=",", lineterminator="\n")
        writer.writerow(header)
        for row in rows:
            writer.writerow(row)
