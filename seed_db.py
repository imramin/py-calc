"""
seed_db.py — generates mock_db.json for the PaySafe dummy payment app.

PaySafe is a bKash-style mobile financial service used only as a mock backend
for this assignment. The data is 100% fake and deterministic (SEED = 42):

    * 120 users  (U-001 .. U-120) with names, phones, wallet balances, status
    * 300 transactions (TXN-001 .. TXN-300) with type, amount, fee, status,
      timestamp, sender/receiver — a mix of success / failed / pending

Run:  python seed_db.py
"""
from __future__ import annotations

import json
import random
from datetime import datetime, timedelta
from pathlib import Path

SEED = 42
N_USERS = 120
N_TRANSACTIONS = 300

# Fixed reference time => re-running the seed always produces the same file.
BASE_TIME = datetime(2026, 12, 31, 12, 0, 0)

FIRST_NAMES = [
    "Amin", "Rahim", "Karim", "Jashim", "Suman", "Rina", "Priya", "Fatema",
    "Nusrat", "Tanvir", "Mehedi", "Sadia", "Rifat", "Tapash", "Babul",
    "Shirley", "Jobaer", "Liton", "Sanjida", "Tamim", "Nafisa", "Emon",
    "Rupa", "Kawser", "Habibur", "Sajib", "Purni", "Alamgir", "Shamim",
    "Yeasin",
]
LAST_NAMES = [
    "Islam", "Ahmed", "Khan", "Patwary", "Begum", "Hossain", "Uddin",
    "Chandra", "Sarkar", "Molla", "Bhuiyan", "Howlader", "Mistry", "Sheikh",
    "Akter",
]
# A few Bengali-script names for flavor.
BENGALI_FIRST_NAMES = ["রহিম", "করিম", "সুমাইয়া", "হোসেন", "জাহিদ", "তানভীর", "সাদিয়া", "রিফাত"]

TX_TYPES = ["send", "receive", "cash_out", "top_up"]
TX_TYPE_WEIGHTS = [45, 20, 20, 15]
TX_STATUSES = ["success", "failed", "pending"]
TX_STATUS_WEIGHTS = [72, 18, 10]


def make_users(rng: random.Random) -> list[dict]:
    users = []
    for i in range(1, N_USERS + 1):
        uid = f"U-{i:03d}"
        if i % 12 == 0:
            name = f"{rng.choice(BENGALI_FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
        else:
            name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
        phone = f"+8801{rng.choice('3456789')}{rng.randint(10_000_000, 99_999_999)}"
        users.append(
            {
                "user_id": uid,
                "name": name,
                "phone": phone,
                "wallet_balance_bdt": round(rng.uniform(150.0, 80_000.0), 2),
                "currency": "BDT",
                "status": "frozen" if i % 23 == 0 else "active",
                "joined_at": (BASE_TIME - timedelta(days=rng.randint(30, 900))).strftime("%Y-%m-%d"),
            }
        )
    return users


def make_transactions(rng: random.Random, users: list[dict]) -> list[dict]:
    uids = [u["user_id"] for u in users]
    txns = []
    for i in range(1, N_TRANSACTIONS + 1):
        tid = f"TXN-{i:03d}"
        ttype = rng.choices(TX_TYPES, weights=TX_TYPE_WEIGHTS)[0]
        from_user = None
        to_user = None
        if ttype == "send":
            from_user = rng.choice(uids)
            to_user = rng.choice([u for u in uids if u != from_user])
        elif ttype == "receive":
            to_user = rng.choice(uids)
            from_user = rng.choice([u for u in uids if u != from_user])
        elif ttype == "cash_out":
            from_user = rng.choice(uids)
            to_user = None
        else:  # top_up
            from_user = None
            to_user = rng.choice(uids)
        amount = round(rng.uniform(50.0, 25_000.0), 2)
        fee = round(amount * 0.015, 2) if ttype in ("send", "cash_out") else 0.0
        status = rng.choices(TX_STATUSES, weights=TX_STATUS_WEIGHTS)[0]
        ts = BASE_TIME - timedelta(minutes=rng.randint(0, 30 * 24 * 60))
        txns.append(
            {
                "transaction_id": tid,
                "type": ttype,
                "from_user": from_user,
                "to_user": to_user,
                "amount_bdt": amount,
                "fee_bdt": fee,
                "status": status,
                "timestamp": ts.strftime("%Y-%m-%dT%H:%M:%S"),
            }
        )
    txns.sort(key=lambda t: t["timestamp"])
    return txns


def main() -> None:
    rng = random.Random(SEED)
    users = make_users(rng)
    db = {
        "meta": {
            "app": "PaySafe",
            "description": "Dummy bKash-style mobile financial service. MOCK DATA ONLY.",
            "currency": "BDT",
            "seed": SEED,
            "generated_at": BASE_TIME.isoformat(),
            "user_count": N_USERS,
            "transaction_count": N_TRANSACTIONS,
        },
        "users": users,
        "transactions": make_transactions(rng, users),
    }
    out = Path(__file__).resolve().parent / "mock_db.json"
    out.write_text(json.dumps(db, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"seeded {out.name}: {N_USERS} users, {N_TRANSACTIONS} transactions "
          f"({sum(1 for t in db['transactions'] if t['status'] == 'failed')} failed, "
          f"{sum(1 for t in db['transactions'] if t['status'] == 'pending')} pending)")


if __name__ == "__main__":
    main()