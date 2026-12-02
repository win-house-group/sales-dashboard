#!/usr/bin/env python3
"""Fill empty access codes in users.json. The file stays uncommitted.

    python3 gen_codes.py --users users.json
"""

from __future__ import annotations

import argparse
import json
import secrets
from pathlib import Path

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"


def make_code(length: int = 14) -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--users", default="users.json")
    parser.add_argument("--length", type=int, default=14)
    args = parser.parse_args()
    path = Path(args.users)
    if not path.exists():
        raise SystemExit(f"找不到 {path}")
    data = json.loads(path.read_text())
    users = data["users"] if isinstance(data, dict) else data
    made = 0
    for user in users:
        if user.get("placeholder") or not user.get("email"):
            continue
        if user.get("code"):
            continue
        user["code"] = make_code(args.length)
        made += 1
        print(f"{user['email']}\t{user['code']}")
    path.write_text(json.dumps({"users": users}, ensure_ascii=False, indent=2) + "\n")
    print(f"wrote {made} codes to {path}")


if __name__ == "__main__":
    main()
