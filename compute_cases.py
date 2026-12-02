"""Turn a weekly SQLite extract into the company-wide snapshot publish.py encrypts.

The pipeline database (snapshots + cases + rep_map + grade_map) is preferred.
Owner and unit rules follow the weekly pipeline: rep_map, customer-name notes,
and the ex-staff reassignment. A flat table is still accepted as a fallback.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sqlite3
from collections import defaultdict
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


# Optional Salesforce columns. The current snapshot does not have most of these;
# weekly CSVs and the cases table may add them later. Matching ignores case and
# extra whitespace. Empty values stay blank and the dashboard shows 「—」.
EXTRA_FIELDS = {
    "progress": ["進展", "描述", "Description", "description", "progress"],
    "contact": ["聯絡人", "联系人", "Contact", "contact"],
    "modelName": ["機種名稱", "机种名称", "Model Name", "model_name", "model"],
    "endCustomer": ["終端客戶", "终端客户", "End Customer", "end_customer"],
    "kind": ["種類", "种类"],
    "odmOem": ["ODM/OEM", "odm_oem"],
    "requirement": ["需求特定值"],
    "application": ["應用產品", "应用产品", "Application", "application"],
    "icPart": ["IC品牌/料號", "IC品牌/料号"],
    "evtDate": ["EVT Date", "evt_date", "EVT"],
    "dvtDate": ["DVT Date", "dvt_date", "DVT"],
    "pvtDate": ["PVT Date", "pvt_date", "PVT"],
    "mpDate": ["MP Date", "mp_date", "MP"],
    "partNote": ["產品料號備註", "产品料号备注"],
    "closeReason": ["Close理由", "Close Reason", "close_reason"],
    "currency": ["本案幣別", "本案币别"],
    "qtyUnit": ["數量單位", "数量单位"],
    "monthlyDemand": ["月需求 (K set/Month)", "月需求（K set / Month)", "月需求", "Monthly Demand"],
    "projectType": ["Project Type", "project_type"],
    "mainBrand": ["主要購買品牌/供應商", "主要购买品牌/供应商"],
}
LIXIA_NOTES = [
    (("任玫琼", "任玫瓊"), "任玫琼"),
    (("梁文超",), "梁文超"),
    (("林泽鑫", "林澤鑫"), "林泽鑫"),
    (("蒋雅茜", "蔣雅茜"), "蒋雅茜"),
    (("赵泽楷", "趙澤楷", "赵泽铠", "趙澤鎧"), "趙澤鎧"),
]
NOTE_OWNERS = [
    (["邹梦林", "鄒夢林"], "邹梦林", "大陸", "成都", {"郑红", "马凡", "Lixia", "邹梦林"}),
    (["陈昊", "陳昊"], "陈昊", "大陸", "成都", {"郑红", "马凡", "Lixia", "陈昊"}),
    (["李欢欢", "李歡歡"], "李欢欢", "大陸", "上海", {"石爱松", "Lixia", "李欢欢"}),
    (["文高玮", "文高偉", "文高伟"], "文高玮", "大陸", "上海", {"石爱松", "Lixia", "林志权", "文高玮"}),
]
TRANSF = {"任玫琼", "梁文超", "蒋雅茜", "林泽鑫", "趙澤鎧", "文高玮", "邹梦林", "陈昊", "李欢欢"}
NOTE_PER = r"(任玫琼|梁文超|林泽鑫|林澤鑫|文高玮|文高偉|文高伟|李欢欢|李歡歡|蒋雅茜|黃夢珊|黄梦珊|曾静瑶|曾靜瑤|邹梦林|鄒夢林|陈昊|陳昊|田佳婷|赵泽楷|赵泽铠|趙澤楷|趙澤鎧|许茂)"
IMPORT_MIN = 1000


def _fold(value: str) -> str:
    return str(value or "").casefold()


def _same(a, b) -> bool:
    return _fold(a) == _fold(b)


def _in(name, names) -> bool:
    key = _fold(name)
    return any(key == _fold(other) for other in names)


def _norm_customer(value: str) -> str:
    text = str(value or "").replace("\xa0", " ").replace("\u3000", " ").strip()
    text = re.sub(r"[（(]\s*" + NOTE_PER + r"\s*[）)]", "", text)
    text = re.sub(r"(===?|＝+|—+|–+|---+)\s*" + NOTE_PER + r".*$", "", text)
    return re.sub(r"\s+", "", text)


def _nk(value: str) -> str:
    return re.sub(r"\s+", "", str(value or "").replace("\xa0", " ").replace("\u3000", " "))


def _is_salesforce(conn: sqlite3.Connection) -> bool:
    names = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    return {"snapshots", "cases", "rep_map"}.issubset(names)


def _norm_header(name: str) -> str:
    text = re.sub(r"\s+", " ", str(name or "").strip()).casefold()
    return text.replace("（", "(").replace("）", ")")


def _header_matches(header: str, alias: str) -> bool:
    if header == alias:
        return True
    if header.startswith(alias + " ") or header.startswith(alias + "("):
        return True
    return alias.startswith("月需求") and header.startswith("月需求")


def _hidden_header(norm: str) -> bool:
    return (
        norm.startswith("中文簡稱")
        or norm.startswith("customer(en")
        or norm.startswith("競爭對手")
        or norm.startswith("單位用量")
    )


def _match_headers(names) -> dict[str, str]:
    available = [(_norm_header(name), name) for name in names if not _hidden_header(_norm_header(name))]
    found = {}
    for field, aliases in EXTRA_FIELDS.items():
        keys = [_norm_header(alias) for alias in aliases]
        for norm, original in available:
            if any(_header_matches(norm, alias) for alias in keys):
                found[field] = original
                break
    return found


def _column_map(conn: sqlite3.Connection) -> dict[str, str]:
    cols = [row[1] for row in conn.execute("PRAGMA table_info(cases)")]
    return _match_headers(cols)


DETAIL_DB = {
    "contact": "contact",
    "model_name": "modelName",
    "end_customer": "endCustomer",
    "genre": "kind",
    "odm_oem": "odmOem",
    "demand_value": "requirement",
    "application": "application",
    "ic_chip": "icPart",
    "evt_date": "evtDate",
    "dvt_date": "dvtDate",
    "pvt_date": "pvtDate",
    "mp_date": "mpDate",
    "progress": "progress",
    "material_note": "partNote",
    "close_reason": "closeReason",
    "currency": "currency",
    "qty_unit": "qtyUnit",
    "monthly_demand_k": "monthlyDemand",
    "project_type": "projectType",
    "competitor_suppliers": "mainBrand",
}


def _load_case_details(conn: sqlite3.Connection, snapshot_id: int) -> dict[str, dict]:
    names = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "case_details" not in names:
        return {}
    present = {row[1] for row in conn.execute("PRAGMA table_info(case_details)")}
    mapping = {src: dst for src, dst in DETAIL_DB.items() if src in present}
    if not mapping:
        return {}
    selected = list(mapping)
    sql = "SELECT case_key, " + ", ".join(quote(column) for column in selected) + " FROM case_details WHERE snapshot_id=?"
    found = {}
    for record in conn.execute(sql, (snapshot_id,)):
        fields = {}
        for index, src in enumerate(selected):
            text = str(record[index + 1] or "").strip()
            if text:
                fields[mapping[src]] = text
        if fields:
            found[record[0]] = fields
    return found


def _stage_history(conn: sqlite3.Connection) -> dict[str, list[dict]]:
    snaps = list(conn.execute("SELECT id, export_date FROM snapshots ORDER BY export_date"))
    history: dict[str, list[dict]] = {}
    if len(snaps) >= 2:
        for sid, exported in snaps:
            day = parse_day(exported)
            for key, stage in conn.execute("SELECT case_key, stage FROM cases WHERE snapshot_id=?", (sid,)):
                stage = str(stage or "")
                prior = history.setdefault(key, [])
                if not prior or prior[-1]["stage"] != stage:
                    prior.append({"date": day, "stage": stage})
    changes = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='case_changes'"
    ).fetchone()
    if changes:
        for key, to_date, new_value in conn.execute(
            "SELECT case_key, to_date, new_value FROM case_changes WHERE kind IN ('stage', 'closed') ORDER BY to_date"
        ):
            day = parse_day(to_date)
            stage = str(new_value or "")
            prior = history.setdefault(key, [])
            if not prior or prior[-1]["stage"] != stage or prior[-1]["date"] != day:
                if prior and prior[-1]["stage"] == stage:
                    continue
                prior.append({"date": day, "stage": stage})
    if len(snaps) < 2:
        # A single snapshot is the current stage, not a change log.
        return {key: rows for key, rows in history.items() if len(rows) >= 2 or any(rows)}
    return history


def _load_maps(conn: sqlite3.Connection):
    reps = {}
    leavers = set()
    leaver_unit = {}
    for name_key, name, region, unit, note, mapped in conn.execute(
        "SELECT name_key, name, region, unit, note, leaver_unit FROM rep_map"
    ):
        reps[_fold(name_key or name)] = {"name": name, "region": region or "未對應", "unit": unit or "未對應", "note": note or ""}
        if note in ("已離職", "留停"):
            leavers.add(name)
        if mapped:
            leaver_unit[name] = mapped
    grades = dict(conn.execute("SELECT customer, grade FROM grade_map"))
    grades_nk = {_nk(key): value for key, value in grades.items()}
    return reps, leavers, leaver_unit, grades, grades_nk


def _blank_case(raw, reps):
    sales = str(raw["sales"] or "").strip()
    rule = reps.get(_fold(sales), {"name": sales or "未對應", "region": "未對應", "unit": "未對應", "note": ""})
    return {
        "id": raw["case_key"],
        "title": str(raw["title"] or "（未命名案件）"),
        "customer": str(raw["customer"] or "（未填客戶）"),
        "stage": str(raw["stage"] or ""),
        "sales": rule["name"] if rule["name"] else sales or "未對應",
        "orig": rule["name"] if rule["name"] else sales or "未對應",
        "region": rule["region"],
        "unit": rule["unit"],
        "note": rule["note"],
        "orig_note": rule["note"],
        "sug": "",
        "sug_region": "",
        "sug_unit": "",
        "reason": "",
        "created": parse_day(raw["created"]),
        "modified": parse_day(raw["modified"]),
        "follow": parse_day(raw["followup"]),
        "progress": str(raw.get("progress") or "").strip(),
        "fields": {key: str(value or "").strip() for key, value in (raw.get("fields") or {}).items() if str(value or "").strip()},
    }


def _note_target(customer: str):
    for pats, name, region, unit, allow in NOTE_OWNERS:
        if any(pat in customer for pat in pats):
            return name, region, unit, pats, allow
    return None


def _apply_rules(rows, reps, leavers):
    for row in rows:
        hit = _note_target(row["customer"])
        if not hit:
            continue
        name, region, unit, pats, allow = hit
        if not _in(row["orig"], allow) and not _in(row["sales"], allow):
            continue
        if row["sales"] != name:
            row["sales"] = name
        row["region"] = region
        row["unit"] = unit
        if row["note"] == "已離職" or _in(row["sales"], leavers):
            row["note"] = ""
        if _in(row["orig"], leavers):
            row["sug"] = name
            row["sug_region"] = region
            row["sug_unit"] = unit
            row["reason"] = f"客戶名稱註明{pats[0]}，依 Tim 確認改列入{unit}"
            if name in ("邹梦林", "陈昊"):
                row["reason"] += "（鄭紅）"
            elif name in ("李欢欢", "文高玮"):
                row["reason"] += "（石愛松）"
    for row in rows:
        if _same(row["orig"], "maxwell") and re.search(r"Marcela", row["title"], re.I):
            row["sales"] = "Marcela"
            row["region"] = "台灣"
            row["unit"] = "二部"
            if row["note"] == "已離職":
                row["note"] = ""
        elif _same(row["orig"], "maxwell") and re.search(r"ANDT-?CHEN|Andy[-\s]?Chen", row["title"], re.I):
            row["sales"] = "Andy"
            row["region"] = "台灣"
            row["unit"] = "二部"
            if row["note"] == "已離職":
                row["note"] = ""
    current = set()
    for row in rows:
        if not _in(row["sales"], leavers | {"maxwell", "Kristin"}):
            current.add(row["sales"])
    best = {}
    scores = defaultdict(lambda: defaultdict(lambda: [0, -1, -1]))
    for row in rows:
        if row["sales"] not in current:
            continue
        slot = scores[row["customer"]][row["sales"]]
        slot[0] += 1
        if row["created"] is not None and row["created"] > slot[1]:
            slot[1] = row["created"]
        if row["modified"] is not None and row["modified"] > slot[2]:
            slot[2] = row["modified"]
    for customer, agg in scores.items():
        best[customer] = sorted(agg.items(), key=lambda item: tuple(item[1]), reverse=True)[0][0]
    for row in rows:
        if not (_same(row["orig"], "maxwell") or _same(row["sales"], "maxwell") or _same(row["sales"], "Kristin") or _same(row["orig"], "Kristin")):
            continue
        if row["sales"] in {"Marcela", "Andy"} and not _same(row["sales"], "maxwell"):
            continue
        if re.search(r"Marcela", row["title"], re.I) or re.search(r"ANDT-?CHEN|Andy[-\s]?Chen", row["title"], re.I):
            continue
        if _same(row["orig"], "maxwell") and _same(row["sales"], "maxwell") and not re.search(r"Kristin", row["title"], re.I):
            continue
        sug = best.get(row["customer"], "")
        row["sales"] = "Kristin"
        row["orig"] = "Kristin"
        row["note"] = "已離職"
        row["orig_note"] = "已離職"
        row["region"] = "未對應"
        row["unit"] = "未對應"
        row["sug_region"] = "台灣"
        row["sug_unit"] = "一部"
        if sug:
            row["sug"] = sug
            row["reason"] = f"已離職（Kristin Hsu，原掛 maxwell），依 Tim 指示歸入台灣一部；同客戶目前亦由 {sug} 負責，建議改掛"
        else:
            row["sug"] = "待分派"
            row["reason"] = "已離職（Kristin Hsu，原掛 maxwell），依 Tim 指示歸入台灣一部；同客戶尚無在職業務，待分派"
    known = {item[1] for item in NOTE_OWNERS} | {"任玫琼", "梁文超", "蒋雅茜", "林泽鑫", "趙澤鎧", "Andy", "Marcela"}
    pending = {
        "Yen": ("台灣", "二部", "已離職，依 Tim 指示歸入台灣二部"),
        "马凡": ("大陸", "成都", "已離職，依 Tim 指示歸入成都（鄭紅）"),
        "许茂": ("大陸", "成都", "已離職，依 Tim 指示歸入成都（鄭紅）"),
        "Lixia": ("大陸", "深圳", "已離職（Lixia），無已知在職業務註記，依 Tim 指示歸入深圳（張鴻仲）單位待分派"),
        "Eric": ("台灣", "二部", "已離職，依 Tim 指示歸入台灣二部"),
        "杨海峰": ("大陸", "深圳", "已離職，依 Tim 指示歸入深圳（張鴻仲）"),
        "楊海峰": ("大陸", "深圳", "已離職，依 Tim 指示歸入深圳（張鴻仲）"),
        "张伟智": ("大陸", "深圳", "已離職，依 Tim 指示歸入深圳（張鴻仲）"),
        "張偉智": ("大陸", "深圳", "已離職，依 Tim 指示歸入深圳（張鴻仲）"),
    }
    for row in rows:
        if row["sug"] in known and row["sug"] != "待分派":
            continue
        for key, (region, unit, reason) in pending.items():
            if _same(row["orig"], key):
                row["sug"] = "待分派"
                row["sug_region"] = region
                row["sug_unit"] = unit
                row["reason"] = reason
                break
    return rows


def _display_unit(row, leaver_unit) -> str:
    if row["unit"] not in ("", "未對應"):
        return row["unit"]
    return row["sug_unit"] or leaver_unit.get(row["sales"]) or leaver_unit.get(row["orig"]) or "未對應"


def _status(row, leavers) -> str:
    if row["note"] == "留停" or _same(row["sales"], "Eason"):
        return "留停"
    if row["note"] == "已離職" or row["sales"] in leavers or _in(row["sales"], leavers):
        return "已離職"
    return ""


def _snapshot_salesforce(conn: sqlite3.Connection) -> dict:
    snap = conn.execute(
        "SELECT id, export_date, export_time FROM snapshots ORDER BY export_date DESC LIMIT 1"
    ).fetchone()
    if not snap:
        raise SystemExit("snapshots 是空的。")
    sid, export_date, export_time = snap
    extra_cols = _column_map(conn)
    extra_sql = "".join(f", {quote(column)}" for column in extra_cols.values())
    reps, leavers, leaver_unit, grades, grades_nk = _load_maps(conn)
    history = _stage_history(conn)
    details = _load_case_details(conn, sid)
    rows = []
    sql = f"""SELECT case_key, sales, customer, title, stage, followup, created, last_modified{extra_sql}
              FROM cases WHERE snapshot_id=?"""
    for record in conn.execute(sql, (sid,)):
        fields = {}
        for offset, field in enumerate(extra_cols):
            fields[field] = record[8 + offset]
        for key, value in (details.get(record[0]) or {}).items():
            if value and not str(fields.get(key) or "").strip():
                fields[key] = value
        raw = {
            "case_key": record[0],
            "sales": record[1],
            "customer": record[2],
            "title": record[3],
            "stage": record[4],
            "followup": record[5],
            "created": record[6],
            "modified": record[7],
            "progress": fields.get("progress") or "",
            "fields": fields,
        }
        if not raw["title"] and not raw["customer"]:
            continue
        row = _blank_case(raw, reps)
        # Lixia cases that name a current rep in the customer.
        if _same(raw["sales"], "lixia"):
            for pats, name in LIXIA_NOTES:
                if any(pat in row["customer"] for pat in pats):
                    rule = reps.get(_fold(name), {"name": name, "region": "大陸", "unit": "深圳", "note": ""})
                    row["sales"] = rule["name"]
                    row["region"] = rule["region"]
                    row["unit"] = rule["unit"]
                    row["note"] = ""
                    row["sug"] = rule["name"]
                    row["sug_region"] = rule["region"]
                    row["sug_unit"] = rule["unit"]
                    row["reason"] = f"客戶名稱註明{pats[0]}，依註記改列入{rule['unit']}"
                    break
        if _same(row["orig"], row["sales"]) and _fold(row["orig"]) in ("sharon", "eason", "刘红秀") and not row["sug"]:
            row["sug"] = "待分派"
            if _fold(row["orig"]) == "刘红秀":
                row["sug_region"], row["sug_unit"] = "大陸", "深圳"
                row["reason"] = "已離職，依 Tim 指示歸入深圳"
            else:
                row["sug_region"], row["sug_unit"] = "台灣", "一部"
                row["reason"] = "已離職／留職停薪，原屬台灣一部"
        rows.append(row)
    _apply_rules(rows, reps, leavers)
    export_day = parse_day(export_date)
    if export_day is None:
        raise SystemExit("快照日期無法解析。")
    created_counts = defaultdict(int)
    for row in rows:
        if row["created"] is not None:
            created_counts[row["created"]] += 1
    import_days = {day for day, count in created_counts.items() if count >= IMPORT_MIN}
    groups = defaultdict(list)
    for row in rows:
        if row["modified"] is None:
            continue
        groups[(row["orig"], row["modified"])].append(row)
    for group in groups.values():
        if len(group) < int(MAP.get("batchThreshold") or 20):
            continue
        for row in group:
            row["batch_edit"] = row["created"] is not None and row["modified"] is not None and row["created"] < row["modified"]
    exp = date(1970, 1, 1) + timedelta(days=export_day)
    try:
        cut_date = exp.replace(year=exp.year - 2)
    except ValueError:
        cut_date = exp.replace(year=exp.year - 2, day=28)
    cut = (cut_date - date(1970, 1, 1)).days
    kept = [row for row in rows if (row["created"] or 0) >= cut or (row["modified"] or 0) >= cut]
    for row in kept:
        grade = grades.get(row["customer"]) or grades_nk.get(_nk(row["customer"])) or ""
        row["grade"] = grade
        row["display_unit"] = _display_unit(row, leaver_unit)
        row["ex"] = _status(row, leavers)
    pairs = []
    index = {}

    def pair_index(row):
        key = (row["sales"], row["display_unit"], row["ex"])
        if key not in index:
            index[key] = len(pairs)
            pairs.append([row["sales"], row["display_unit"], row["ex"]])
        return index[key]

    nw, nc, md, cl = {}, {}, {}, {}
    first_norm = {}
    for row in kept:
        if row["created"] is None or row["created"] in import_days:
            continue
        key = _norm_customer(row["customer"])
        prev = first_norm.get(key)
        if prev is None or (prev["created"], prev["modified"] or 0) > (row["created"], row["modified"] or 0):
            first_norm[key] = row
    norm_count = defaultdict(int)
    for row in kept:
        norm_count[_norm_customer(row["customer"])] += 1
    new_customers = []
    for row in first_norm.values():
        idx = pair_index(row)
        nc[(row["created"], idx)] = nc.get((row["created"], idx), 0) + 1
        new_customers.append({
            "unit": row["display_unit"],
            "owner": row["sales"],
            "customer": row["customer"],
            "grade": row["grade"] or "未分級",
            "firstCase": row["title"],
            "createdDay": row["created"],
            "caseCount": norm_count[_norm_customer(row["customer"])],
        })
    cases = []
    for row in kept:
        idx = pair_index(row)
        batch = bool(row.get("batch_edit"))
        if row["created"] is not None and row["created"] not in import_days:
            nw[(row["created"], idx)] = nw.get((row["created"], idx), 0) + 1
        if row["modified"] and row["created"] and row["modified"] > row["created"] and not batch:
            md[(row["modified"], row["created"], idx)] = md.get((row["modified"], row["created"], idx), 0) + 1
        stage = str(row["stage"])
        if row["modified"] and not batch and (stage.startswith("7") or "專案結束" in stage):
            cl[(row["modified"], idx)] = cl.get((row["modified"], idx), 0) + 1
        cases.append({
            "id": row["id"],
            "name": row["title"],
            "customer": row["customer"],
            "grade": row["grade"],
            "stage": row["stage"],
            "createdDay": row["created"],
            "modifiedDay": row["modified"],
            "followDay": row["follow"],
            "owner": row["sales"],
            "unit": row["display_unit"],
            "ex": row["ex"],
            "originalOwner": row["orig"] if row["orig"] != row["sales"] or row["ex"] else "",
            "progress": row["progress"],
            "stageHistory": history.get(row["id"]) or [],
            "modifiedListed": row["created"] is not None and row["modified"] is not None and row["modified"] > row["created"],
            "importExcluded": row["created"] in import_days,
            "batchEdit": batch,
            **(row.get("fields") or {}),
        })
    alerts, al_counts = _alerts(kept, export_day, pair_index)
    reassignment = _reassignment(kept, leaver_unit)
    first_real = [row["created"] for row in kept if row["created"] and row["created"] not in import_days]
    if import_days:
        first_day = max(import_days) + 1
    else:
        first_day = min(first_real) if first_real else export_day
    label = date(1970, 1, 1) + timedelta(days=export_day)
    return {
        "exportLabel": f"{label.year}/{label.month}/{label.day}",
        "exportTime": export_time or "",
        "exportDay": export_day,
        "firstDay": first_day,
        "snapDates": [label.isoformat()],
        "pairs": pairs,
        "nw": [[day, idx, n] for (day, idx), n in nw.items()],
        "nc": [[day, idx, n] for (day, idx), n in nc.items()],
        "md": [[mod, created, idx, n] for (mod, created, idx), n in md.items()],
        "cl": [[day, idx, n] for (day, idx), n in cl.items()],
        "al": [[0, idx, *counts] for idx, counts in al_counts.items()],
        "cases": cases,
        "alerts": alerts,
        "newCustomers": new_customers,
        "reassignment": reassignment,
        "casesComplete": True,
    }


def _alerts(rows, export_day, pair_index):
    grouped = defaultdict(list)
    for row in rows:
        if row["created"] is None:
            continue
        grouped[_norm_customer(row["customer"])].append(row)
    alerts = []
    counts = defaultdict(lambda: [0, 0, 0, 0])
    for group in grouped.values():
        latest = max(group, key=lambda row: (row["created"] or 0, row["modified"] or 0))
        days = export_day - latest["created"]
        active = [row for row in group if not row["ex"]]
        pick = max(active or group, key=lambda row: (row["created"] or 0, row["modified"] or 0))
        grades = [row["grade"] for row in group if row["grade"] and row["grade"] != "未分級"]
        if any(row["grade"] == "A" for row in group):
            grade = "A"
        else:
            grade = grades[0] if grades else "未分級"
        if grade == "A" and days > 30:
            kind = "a_overdue"
        elif grade != "A" and days > 180:
            kind = "warning"
        elif grade != "A" and days > 90:
            kind = "remind"
        else:
            kind = ""
        idx = pair_index(pick)
        bucket = counts[idx]
        bucket[3] += 1
        if kind == "a_overdue":
            bucket[0] += 1
        elif kind == "remind":
            bucket[1] += 1
        elif kind == "warning":
            bucket[2] += 1
        if not kind:
            continue
        open_count = sum(1 for row in group if not str(row["stage"]).startswith("7") and "專案結束" not in str(row["stage"]))
        alerts.append({
            "kind": kind,
            "unit": pick["display_unit"],
            "owner": pick["sales"],
            "customer": latest["customer"],
            "grade": grade,
            "lastCase": latest["title"],
            "lastDay": latest["created"],
            "days": days,
            "openCount": open_count,
            "caseCount": len(group),
        })
    return alerts, counts


def _reassignment(rows, leaver_unit):
    owners = {}
    units = {}
    for row in rows:
        left = row.get("orig_note") in ("已離職", "留停") or row["orig"] in leaver_unit
        if not left:
            continue
        sug = row["sug"]
        if sug in TRANSF:
            kind = "t"
        elif sug and sug != "待分派":
            kind = "s"
        else:
            kind = "p"
        unit = row["sug_unit"] or leaver_unit.get(row["orig"]) or row["display_unit"]
        slot = owners.setdefault(row["orig"], {"owner": row["orig"], "unit": unit, "total": 0, "open": 0, "assigned": 0, "suggestedOnly": 0, "pending": 0, "pendingOpen": 0})
        if not slot["unit"] or slot["unit"] == "未對應":
            slot["unit"] = unit
        closed = str(row["stage"]).startswith("7") or "專案結束" in str(row["stage"])
        slot["total"] += 1
        if not closed:
            slot["open"] += 1
        if kind == "t":
            slot["assigned"] += 1
        elif kind == "s":
            slot["suggestedOnly"] += 1
        else:
            slot["pending"] += 1
            if not closed:
                slot["pendingOpen"] += 1
        if not unit:
            continue
        urow = units.setdefault(unit, {"unit": unit, "total": 0, "assigned": 0, "pending": 0, "pendingOpen": 0})
        urow["total"] += 1
        if kind == "t":
            urow["assigned"] += 1
        elif kind == "p":
            urow["pending"] += 1
            if not closed:
                urow["pendingOpen"] += 1
    return {
        "byOwner": sorted(owners.values(), key=lambda row: (-row["total"], row["owner"])),
        "byUnit": sorted(units.values(), key=lambda row: (-row["total"], row["unit"])),
    }


def attach_progress_csv(full: dict, path: Path) -> dict:
    """Copy optional Salesforce columns from a CSV onto cases, matched by case key.

    Recognized headers include 描述 / Description / 進展 and the expanded-panel
    fields (聯絡人, 機種名稱, 終端客戶, and the rest). Missing columns are skipped.
    """
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames or []
        matched = _match_headers(fields)
        if not matched or "客戶" not in fields or "案件名稱" not in fields or "建立日期" not in fields:
            return full
        seen = {}
        found = {}
        for record in reader:
            base = f"{record.get('客戶', '')}|{record.get('案件名稱', '')}|{record.get('建立日期', '')}"
            ordinal = seen.get(base, 0)
            seen[base] = ordinal + 1
            values = {field: (record.get(column) or "").strip() for field, column in matched.items()}
            values = {field: text for field, text in values.items() if text}
            if not values:
                continue
            key = hashlib.sha1(f"{base}|{ordinal}".encode()).hexdigest()[:16]
            found[key] = values
    for case in full.get("cases") or []:
        values = found.get(case.get("id"))
        if values:
            case.update(values)
    return full


def snapshot_from_sqlite(path: Path) -> dict:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    if _is_salesforce(conn):
        return _snapshot_salesforce(conn)
    return _snapshot_generic(conn)


def _snapshot_generic(conn: sqlite3.Connection) -> dict:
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
