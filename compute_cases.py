"""Turn a weekly SQLite extract into the company-wide snapshot publish.py encrypts.

Column names follow pipeline/upload_snapshot.py. Owner names are matched
without case sensitivity against config/owner-map.json. Run the existing
apply_owners.py first when the export still uses raw Salesforce names.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MAP = json.loads((ROOT / "config" / "owner-map.json").read_text())
ALIASES = {
    "id": ["id", "sf_id", "opportunity_id"],
    "name": ["name", "案件名稱", "案件名称"],
    "customer": ["customer", "account", "客戶", "客户"],
    "grade": ["grade", "客戶等級", "客户等级"],
    "stage": ["stage", "stagename", "階段", "阶段"],
    "created": ["created", "createddate", "建立日期"],
    "modified": ["modified", "lastmodifieddate", "上次修改", "上次修改日期"],
    "followUp": ["follow_up", "follow", "下次追蹤", "下次追踪"],
    "nextStep": ["next_step", "nextstep", "下一步"],
    "owner": ["owner", "owner_name", "業務", "业务"],
    "originalOwner": ["original_owner", "原負責人", "原负责人"],
    "suggestedOwner": ["suggested_owner", "建議人選", "建议人选"],
    "suggestedUnit": ["suggested_unit", "建議單位", "建议单位"],
    "note": ["note", "註記", "注记"],
    "unitHint": ["unit", "單位", "单位"],
}


def to_day(y: int, m: int, d: int) -> int:
    return (date(y, m, d) - date(1970, 1, 1)).days


def parse_day(value) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and 10000 < value < 40000:
        return int(value)
    text = str(value).strip()
    head = text[:10].replace("/", "-")
    parts = head.split("-")
    if len(parts) >= 3 and len(parts[0]) == 4:
        return to_day(int(parts[0]), int(parts[1]), int(parts[2]))
    return None


def quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def snapshot_from_sqlite(path: Path) -> dict:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    best = None
    for table in tables:
        cols = {row[1].lower(): row[1] for row in conn.execute(f"PRAGMA table_info({quote(table)})")}
        score = sum(1 for key in ("name", "customer", "owner", "created") if any(a.lower() in cols for a in ALIASES[key]))
        count = conn.execute(f"SELECT COUNT(*) FROM {quote(table)}").fetchone()[0]
        if best is None or score > best[0] or (score == best[0] and count > best[1]):
            best = (score, count, table, cols)
    if not best or best[0] < 3:
        raise SystemExit("找不到案件資料表。可用欄位請對上 name/customer/owner/created。")
    _, _, table, cols = best
    mapping = {}
    for key, aliases in ALIASES.items():
        for alias in aliases:
            if alias.lower() in cols:
                mapping[key] = cols[alias.lower()]
                break
    owners = {item["name"].casefold(): item for item in MAP["owners"]}
    rows = []
    for record in conn.execute(f"SELECT * FROM {quote(table)}"):
        raw = {key: record[column] for key, column in mapping.items() if record[column] not in (None, "")}
        owner_name = str(raw.get("owner") or "").strip()
        rule = owners.get(owner_name.casefold())
        created = parse_day(raw.get("created"))
        modified = parse_day(raw.get("modified"))
        if not raw.get("name") and not raw.get("customer"):
            continue
        rows.append({
            "id": str(raw.get("id") or hashlib.sha1(f"{raw.get('name')}|{raw.get('customer')}|{owner_name}|{created}".encode()).hexdigest()[:16]),
            "name": str(raw.get("name") or "（未命名案件）"),
            "customer": str(raw.get("customer") or "（未填客戶）"),
            "grade": str(raw.get("grade") or ""),
            "stage": str(raw.get("stage") or ""),
            "createdDay": created,
            "modifiedDay": modified,
            "followDay": parse_day(raw.get("followUp")),
            "nextStep": str(raw.get("nextStep") or ""),
            "owner": rule["name"] if rule else owner_name or "未對應",
            "unit": rule["unit"] if rule else str(raw.get("unitHint") or "未對應"),
            "ex": rule["ex"] if rule else "",
            "originalOwner": str(raw.get("originalOwner") or ""),
            "suggestedOwner": str(raw.get("suggestedOwner") or ""),
            "suggestedUnit": str(raw.get("suggestedUnit") or ""),
            "modifiedListed": created is not None and modified is not None and modified > created,
            "importExcluded": created == to_day(2025, 5, 16),
            "batchEdit": False,
        })
    today = date.today()
    export_day = max([day for row in rows for day in (row["createdDay"], row["modifiedDay"]) if day] or [to_day(today.year, today.month, today.day)])
    cut = export_day - int(MAP.get("scopeDays") or 730)
    kept = [row for row in rows if (row["createdDay"] or 0) >= cut or (row["modifiedDay"] or 0) >= cut]
    groups: dict[tuple, list] = {}
    for row in kept:
        if row["modifiedDay"] is None:
            continue
        groups.setdefault((row["owner"], row["modifiedDay"]), []).append(row)
    threshold = int(MAP.get("batchThreshold") or 20)
    for group in groups.values():
        if len(group) < threshold:
            continue
        for row in group:
            if row["createdDay"] != row["modifiedDay"]:
                row["batchEdit"] = True
    pairs = []
    index = {}
    def pair_index(row):
        key = (row["owner"], row["unit"], row["ex"])
        if key not in index:
            index[key] = len(pairs)
            pairs.append([row["owner"], row["unit"], row["ex"]])
        return index[key]
    nw, nc, md, cl = {}, {}, {}, {}
    first = {}
    for row in kept:
        if row["createdDay"] is None:
            continue
        prev = first.get(row["customer"])
        if prev is None or prev["createdDay"] > row["createdDay"]:
            first[row["customer"]] = row
    new_customers = []
    for row in first.values():
        if row["importExcluded"]:
            continue
        idx = pair_index(row)
        nc[(row["createdDay"], idx)] = nc.get((row["createdDay"], idx), 0) + 1
        new_customers.append({"unit": row["unit"], "owner": row["owner"], "customer": row["customer"], "grade": row["grade"] or "未分級", "firstCase": row["name"], "createdDay": row["createdDay"], "caseCount": sum(1 for item in kept if item["customer"] == row["customer"])})
    for row in kept:
        idx = pair_index(row)
        if row["createdDay"] is not None and not row["importExcluded"]:
            nw[(row["createdDay"], idx)] = nw.get((row["createdDay"], idx), 0) + 1
        if row["modifiedDay"] and row["createdDay"] and row["modifiedDay"] > row["createdDay"] and not row["batchEdit"]:
            md[(row["modifiedDay"], row["createdDay"], idx)] = md.get((row["modifiedDay"], row["createdDay"], idx), 0) + 1
        if row["modifiedDay"] and not row["batchEdit"] and (str(row["stage"]).startswith("7") or "專案結束" in str(row["stage"])):
            cl[(row["modifiedDay"], idx)] = cl.get((row["modifiedDay"], idx), 0) + 1
    first_real = [row["createdDay"] for row in kept if row["createdDay"] and not row["importExcluded"]]
    label = date(1970, 1, 1) + timedelta(days=export_day)
    return {
        "exportLabel": f"{label.year}/{label.month}/{label.day}",
        "exportTime": "",
        "exportDay": export_day,
        "firstDay": min(first_real) if first_real else export_day,
        "snapDates": [label.isoformat()],
        "pairs": pairs,
        "nw": [[day, idx, n] for (day, idx), n in nw.items()],
        "nc": [[day, idx, n] for (day, idx), n in nc.items()],
        "md": [[mod, created, idx, n] for (mod, created, idx), n in md.items()],
        "cl": [[day, idx, n] for (day, idx), n in cl.items()],
        "al": [],
        "cases": kept,
        "alerts": [],
        "newCustomers": new_customers,
        "reassignment": {"byOwner": [], "byUnit": []},
        "casesComplete": True,
    }
