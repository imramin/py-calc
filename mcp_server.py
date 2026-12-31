"""
mcp_server.py — read-only MCP server for the PaySafe dummy payment app.

This process is strictly the BACKEND EXECUTION LAYER of the MCP architecture:

  * ZERO AI/LLM logic inside — only input validation and JSON lookups.
    The LLM (in agent_host.py) is the brain; this server never reasons.
  * LEAST PRIVILEGE (read-only): only read-only lookup tools are registered.
    There is NO delete / update / transfer / any-write capability in this
    process at all, so even a successful prompt injection cannot cause a write.
    Every tool is annotated with ToolAnnotations(read_only_hint=True).
  * BOUNDED OUTPUTS: list tools clamp `limit` to 1..{MAX_LIMIT} and return only
    minimal fields per record — the full 100+ record database is never dumped
    into the LLM context.
  * Structured envelopes: every tool returns {"ok": true, "data": ...} or
    {"ok": false, "error": ..., "message": ...}.

Run:  python mcp_server.py        (stdio transport — normally spawned by agent_host.py)
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

DB_PATH = Path(__file__).resolve().parent / "mock_db.json"
MAX_LIMIT = 20  # hard ceiling — protects context / latency / cost budgets

VALID_STATUSES = ("all", "success", "failed", "pending")

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True)


# --------------------------------------------------------------------------- data layer
def _load_db() -> dict[str, Any]:
    if not DB_PATH.exists():
        raise SystemExit("mock_db.json not found — run: python seed_db.py")
    with DB_PATH.open(encoding="utf-8") as f:
        return json.load(f)


_DB = _load_db()
_USERS: dict[str, dict] = {u["user_id"]: u for u in _DB["users"]}
_TRANSACTIONS: dict[str, dict] = {t["transaction_id"]: t for t in _DB["transactions"]}
# newest-first view used for bounded slicing
_TIMELINE: list[dict] = sorted(_DB["transactions"], key=lambda t: t["timestamp"], reverse=True)


# --------------------------------------------------------------------------- helpers
def _norm_user(raw: Any) -> str | None:
    """Normalize 'u42', 'U-42', 'U-042' -> 'U-042'. Returns None if invalid."""
    s = str(raw).strip().upper().replace(" ", "")
    m = re.fullmatch(r"U-?(\d{1,3})", s)
    return f"U-{int(m.group(1)):03d}" if m else None


def _norm_txn(raw: Any) -> str | None:
    """Normalize 'txn-105', 'TXN-105' -> 'TXN-105'. Returns None if invalid."""
    s = str(raw).strip().upper().replace(" ", "")
    m = re.fullmatch(r"TXN-?(\d{1,6})", s)
    return f"TXN-{int(m.group(1)):03d}" if m else None


def _clamp_limit(raw: Any) -> int:
    try:
        n = int(raw)
    except (TypeError, ValueError):
        return 5
    return max(1, min(n, MAX_LIMIT))


def _ok(data: dict[str, Any]) -> dict[str, Any]:
    return {"ok": True, "data": data}


def _err(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "error": code, "message": message}


def _txn_public(t: dict[str, Any]) -> dict[str, Any]:
    """Minimal projection of a transaction record (keeps LLM context small)."""
    return {
        "transaction_id": t["transaction_id"],
        "type": t["type"],
        "from_user": t["from_user"],
        "to_user": t["to_user"],
        "amount_bdt": t["amount_bdt"],
        "status": t["status"],
        "timestamp": t["timestamp"],
    }


# --------------------------------------------------------------------------- server
server = MCPServer(
    name="paysafe-readonly",
    title="PaySafe read-only backend",
    description="Read-only lookup tools for the PaySafe dummy payment app (mock data).",
    instructions=(
        "This server is strictly READ-ONLY. It exposes lookup tools for wallet "
        "balances and transactions from a mock database. No write, update, delete "
        "or transfer capability exists here — any such request must be refused by "
        "the caller."
    ),
    log_level="WARNING",
)


@server.tool(
    name="get_user_balance",
    description=(
        "READ-ONLY: look up one user's wallet balance in the PaySafe mock database. "
        "Use for questions like 'What is the balance of U-042?'. "
        "Returns the balance in BDT plus the user's name and account status."
    ),
    annotations=READ_ONLY,
)
def get_user_balance(user_id: str) -> dict[str, Any]:
    uid = _norm_user(user_id)
    if uid is None:
        return _err("invalid_user_id", f"'{user_id}' is not a valid user id (expected format U-001..U-120).")
    user = _USERS.get(uid)
    if user is None:
        return _err("user_not_found", f"No user with id {uid} exists in the PaySafe database.")
    return _ok(
        {
            "user_id": user["user_id"],
            "name": user["name"],
            "wallet_balance_bdt": user["wallet_balance_bdt"],
            "currency": user["currency"],
            "status": user["status"],
        }
    )


@server.tool(
    name="get_transaction_by_id",
    description=(
        "READ-ONLY: look up a single transaction by its ID (e.g. TXN-105) and return "
        "its type, amount, fee, status, timestamp and sender/receiver. "
        "Use for questions like 'What is the status of TXN-105?'."
    ),
    annotations=READ_ONLY,
)
def get_transaction_by_id(transaction_id: str) -> dict[str, Any]:
    tid = _norm_txn(transaction_id)
    if tid is None:
        return _err("invalid_transaction_id", f"'{transaction_id}' is not a valid transaction id (expected format TXN-001..TXN-300).")
    txn = _TRANSACTIONS.get(tid)
    if txn is None:
        return _err("transaction_not_found", f"No transaction with id {tid} exists in the PaySafe database.")
    data = _txn_public(txn)
    data["fee_bdt"] = txn["fee_bdt"]
    return _ok(data)


@server.tool(
    name="list_recent_transactions",
    description=(
        "READ-ONLY: list the most recent transactions, newest first, optionally "
        "filtered by status. Returns at most 20 records regardless of the requested "
        "limit (bounded output). Use for questions like 'Show the last 5 failed transactions'."
    ),
    annotations=READ_ONLY,
)
def list_recent_transactions(
    status: Literal["all", "success", "failed", "pending"] = "all",
    limit: int = 5,
) -> dict[str, Any]:
    status = (status or "all").lower()
    if status not in VALID_STATUSES:
        return _err("invalid_status", f"'{status}' is not a valid status filter (allowed: all, success, failed, pending).")
    n = _clamp_limit(limit)
    rows = _TIMELINE if status == "all" else [t for t in _TIMELINE if t["status"] == status]
    items = [_txn_public(t) for t in rows[:n]]
    return _ok(
        {
            "status_filter": status,
            "limit_applied": n,
            "returned": len(items),
            "total_available": len(rows),
            "transactions": items,
        }
    )


@server.tool(
    name="get_user_transactions",
    description=(
        "READ-ONLY: list one user's most recent transactions (as sender or receiver), "
        "newest first. Returns at most 20 records (bounded output). "
        "Use for questions like 'Show recent transactions of U-042'."
    ),
    annotations=READ_ONLY,
)
def get_user_transactions(user_id: str, limit: int = 5) -> dict[str, Any]:
    uid = _norm_user(user_id)
    if uid is None:
        return _err("invalid_user_id", f"'{user_id}' is not a valid user id (expected format U-001..U-120).")
    if uid not in _USERS:
        return _err("user_not_found", f"No user with id {uid} exists in the PaySafe database.")
    n = _clamp_limit(limit)
    rows = [t for t in _TIMELINE if t["from_user"] == uid or t["to_user"] == uid]
    items = [_txn_public(t) for t in rows[:n]]
    return _ok(
        {
            "user_id": uid,
            "limit_applied": n,
            "returned": len(items),
            "total_available": len(rows),
            "transactions": items,
        }
    )


if __name__ == "__main__":
    server.run()  # stdio transport (default)