#!/usr/bin/env python3
"""Build the static sales dashboard.

Reads a local users.json (never commit it) and either the weekly SQLite
database or a seed directory, then writes encrypted scope bundles and key
envelopes into site/. The HTML and JS in site/ contain no case rows.

    python3 gen_codes.py
    python3 publish.py --sqlite ./sf.db
    python3 publish.py --rotate jackie@tdk-winhouse.com.tw

Weekly commit: site/data/ only, unless the shell in web/ also changed.
"""

from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import json
import os
import shutil
import sqlite3
import unicodedata
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT = Path(__file__).resolve().parent
PEPPER = "winhouse-sales-dashboard-v1"
ITERATIONS = 600_000
TW = ["一部", "二部", "三部", "管理層(台灣)", "MIS", "PM"]
CN = ["深圳", "廈門", "上海", "成都", "北京", "香港", "管理層(大陸)"]
SCOPES: dict[str, list[str] | None] = {
    "company": None,
    "tw": TW,
    "cn": CN,
    "tw1": ["一部"],
    "tw2": ["二部"],
    "tw3": ["三部"],
    "sz": ["深圳"],
    "xm": ["廈門"],
    "sh": ["上海"],
    "cd": ["成都"],
    "bj": ["北京"],
    "hk": ["香港"],
    "shcd": ["上海", "成都"],
    "pm": ["PM"],
    "twm": ["管理層(台灣)"],
    "cnm": ["管理層(大陸)"],
    "mis": ["MIS"],
}


def norm_email(value: str) -> str:
    return unicodedata.normalize("NFKC", value).strip().lower()


def norm_code(value: str) -> str:
    return unicodedata.normalize("NFKC", value).strip()


def envelope_id(email: str) -> str:
    return hashlib.sha256(f"{norm_email(email)}|{PEPPER}".encode()).hexdigest()


def derive_key(email: str, code: str, salt: bytes) -> bytes:
    material = f"{norm_email(email)}\n{norm_code(code)}".encode()
    return hashlib.pbkdf2_hmac("sha256", material, salt, ITERATIONS, dklen=32)


def aes_encrypt(key: bytes, plaintext: bytes, aad: bytes) -> tuple[bytes, bytes]:
    nonce = os.urandom(12)
    return nonce, AESGCM(key).encrypt(nonce, plaintext, aad)


def aes_decrypt(key: bytes, nonce: bytes, ciphertext: bytes, aad: bytes) -> bytes:
    return AESGCM(key).decrypt(nonce, ciphertext, aad)


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


def scope_payload(full: dict, units: list[str] | None) -> dict:
    series = scope_series(full, units)
    def keep(rows):
        if units is None:
            return rows
        allowed = set(units)
        return [row for row in rows if row.get("unit") in allowed]
    reassignment = full.get("reassignment") or {"byOwner": [], "byUnit": []}
    return {
        "exportLabel": full["exportLabel"],
        "exportTime": full.get("exportTime") or "",
        "exportDay": full["exportDay"],
        "firstDay": full["firstDay"],
        "snapDates": series["snapDates"],
        "pairs": series["pairs"],
        "nw": series["nw"],
        "nc": series["nc"],
        "md": series["md"],
        "cl": series["cl"],
        "al": series["al"],
        "cases": keep(full.get("cases") or []),
        "alerts": keep(full.get("alerts") or []),
        "newCustomers": keep(full.get("newCustomers") or []),
        "reassignment": {
            "byOwner": [row for row in reassignment.get("byOwner") or [] if row.get("owner") != "合計" and (units is None or row.get("unit") in units) and not (row.get("owner") == "Lixia" and row.get("assigned", 0) > 0 and units is not None and not ("深圳" in units and "廈門" in units))],
            "byUnit": [row for row in reassignment.get("byUnit") or [] if row.get("unit") != "合計" and (units is None or row.get("unit") in units)],
        },
        "casesComplete": bool(full.get("casesComplete")),
    }


def scope_series(full: dict, units: list[str] | None) -> dict:
    base = {
        "snapDates": full.get("snapDates") or [],
        "pairs": full["pairs"],
        "nw": full["nw"],
        "nc": full["nc"],
        "md": full["md"],
        "cl": full["cl"],
        "al": full["al"],
    }
    if units is None:
        return base
    allow = set(units)
    mapping: dict[int, int] = {}
    pairs = []
    for index, pair in enumerate(base["pairs"]):
        if pair[1] in allow:
            mapping[index] = len(pairs)
            pairs.append(pair)
    def count(rows, at):
        out = []
        for row in rows:
            if row[at] in mapping:
                copied = list(row)
                copied[at] = mapping[row[at]]
                out.append(copied)
        return out
    return {
        "snapDates": base["snapDates"],
        "pairs": pairs,
        "nw": count(base["nw"], 1),
        "nc": count(base["nc"], 1),
        "cl": count(base["cl"], 1),
        "md": count(base["md"], 2),
        "al": count(base["al"], 1),
    }


def load_seed(path: Path) -> dict:
    raw = json.loads((path / "series.json").read_text())
    meta = raw["meta"]
    return {
        "exportLabel": meta["exportLabel"],
        "exportTime": meta.get("exportTime") or "",
        "exportDay": meta["exportDay"],
        "firstDay": meta["firstDay"],
        "snapDates": meta["snapDates"],
        "pairs": raw["pairs"],
        "nw": raw["nw"],
        "nc": raw["nc"],
        "md": raw["md"],
        "cl": raw["cl"],
        "al": raw["al"],
        "cases": json.loads((path / "cases.json").read_text()),
        "alerts": json.loads((path / "alerts.json").read_text()),
        "newCustomers": json.loads((path / "new-customers.json").read_text()),
        "reassignment": json.loads((path / "reassignment.json").read_text()),
        "casesComplete": False,
    }


def load_users(path: Path) -> list[dict]:
    data = json.loads(path.read_text())
    return data["users"] if isinstance(data, dict) else data


def copy_shell(site: Path) -> None:
    web = ROOT / "web"
    if site.exists():
        for child in site.iterdir():
            if child.name == "data":
                continue
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
    else:
        site.mkdir(parents=True)
    for item in web.iterdir():
        target = site / item.name
        if item.is_dir():
            shutil.copytree(item, target)
        else:
            shutil.copy2(item, target)


def write_bundles(full: dict, users: list[dict], site: Path) -> None:
    data_root = site / "data"
    if data_root.exists():
        shutil.rmtree(data_root)
    (data_root / "s").mkdir(parents=True)
    (data_root / "e").mkdir(parents=True)
    keys: dict[str, bytes] = {}
    for scope, units in SCOPES.items():
        payload = scope_payload(full, units)
        raw = gzip.compress(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0)
        key = AESGCM.generate_key(bit_length=256)
        nonce, ct = aes_encrypt(key, raw, scope.encode())
        (data_root / "s" / f"{scope}.bin").write_bytes(nonce + ct)
        keys[scope] = key
    for user in users:
        email = user.get("email") or ""
        code = user.get("code") or ""
        if not email or not code or user.get("placeholder"):
            continue
        scope = user["scope"]
        if scope not in keys:
            raise SystemExit(f"{email} 的範圍 {scope} 沒有對應的資料包")
        secret = {"v": 1, "scope": scope, "name": user.get("name") or "", "role": user.get("role") or "user", "key": b64(keys[scope])}
        salt = os.urandom(16)
        wrapping = derive_key(email, code, salt)
        nonce, ct = aes_encrypt(wrapping, json.dumps(secret, ensure_ascii=False, separators=(",", ":")).encode(), b"")
        envelope = {"v": 1, "kdf": "PBKDF2-SHA256", "iter": ITERATIONS, "salt": b64(salt), "iv": b64(nonce), "ct": b64(ct)}
        (data_root / "e" / f"{envelope_id(email)}.json").write_text(json.dumps(envelope, separators=(",", ":")))
    (data_root / "manifest.json").write_text(json.dumps({"kdf": "PBKDF2-SHA256", "iter": ITERATIONS, "scopes": sorted(SCOPES)}, separators=(",", ":")))


def rotate(email: str, users_path: Path, site: Path) -> None:
    users = load_users(users_path)
    target = next((user for user in users if norm_email(user.get("email") or "") == norm_email(email)), None)
    if not target or not target.get("code"):
        raise SystemExit("找不到這位使用者，或還沒有舊通行碼。")
    env_path = site / "data" / "e" / f"{envelope_id(email)}.json"
    env = json.loads(env_path.read_text())
    old = derive_key(email, target["code"], base64.b64decode(env["salt"]))
    secret = json.loads(aes_decrypt(old, base64.b64decode(env["iv"]), base64.b64decode(env["ct"]), b""))
    from gen_codes import make_code
    new_code = make_code()
    target["code"] = new_code
    salt = os.urandom(16)
    wrapping = derive_key(email, new_code, salt)
    nonce, ct = aes_encrypt(wrapping, json.dumps(secret, ensure_ascii=False, separators=(",", ":")).encode(), b"")
    env_path.write_text(json.dumps({"v": 1, "kdf": "PBKDF2-SHA256", "iter": ITERATIONS, "salt": b64(salt), "iv": b64(nonce), "ct": b64(ct)}, separators=(",", ":")))
    users_path.write_text(json.dumps({"users": users}, ensure_ascii=False, indent=2) + "\n")
    print(f"{norm_email(email)}\t{new_code}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Encrypt per-scope bundles and write site/.")
    parser.add_argument("--users", default="users.json")
    parser.add_argument("--sqlite")
    parser.add_argument("--seed")
    parser.add_argument("--out", default="site")
    parser.add_argument("--csv", help="Optional opportunities CSV. A 描述 or Description column is stored as case progress.")
    parser.add_argument("--rotate", metavar="EMAIL")
    args = parser.parse_args()
    users_path = Path(args.users)
    site = Path(args.out)
    if args.rotate:
        rotate(args.rotate, users_path, site)
        return
    if not users_path.exists():
        raise SystemExit("找不到 users.json。先執行 python3 gen_codes.py，這個檔案不要提交。")
    if bool(args.sqlite) == bool(args.seed):
        raise SystemExit("請指定 --sqlite 每週資料庫，或 --seed 種子目錄，二擇一。")
    full = load_sqlite(Path(args.sqlite)) if args.sqlite else load_seed(Path(args.seed))
    if args.csv:
        from compute_cases import attach_progress_csv
        attach_progress_csv(full, Path(args.csv))
    copy_shell(site)
    write_bundles(full, load_users(users_path), site)
    print(f"wrote {site}")


def load_sqlite(path: Path) -> dict:
    from compute_cases import snapshot_from_sqlite
    return snapshot_from_sqlite(path)


if __name__ == "__main__":
    main()
