"""Transaction-local reversal evidence. Internal callers only, no HTTP authority."""
import hashlib
import json
import re
import uuid


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(encode(value).encode("utf-8")).hexdigest()


def snapshot(conn, bill_id):
    header = conn.execute("SELECT * FROM bills WHERE bill_id=?", (bill_id,)).fetchone()
    if not header:
        raise ValueError("Original bill not found.")
    allowed = ("bill_id", "bill_no", "bill_date", "bill_status", "deleted", "original_bill_id",
               "total_amount", "total_profit", "total_savings", "payment_mode", "cash_amount",
               "upi_amount", "change_given", "discount_amount", "discount_type", "is_edited")
    lines = [dict(r) for r in conn.execute(
        "SELECT * FROM bill_items WHERE bill_id=? ORDER BY id", (bill_id,))]
    related = [dict(r) for r in conn.execute(
        "SELECT bill_id,bill_status,total_amount,deleted FROM bills WHERE original_bill_id=? ORDER BY bill_id",
        (bill_id,))]
    related_lines = [dict(r) for r in conn.execute(
        """SELECT i.* FROM bill_items i JOIN bills b ON b.bill_id=i.bill_id
           WHERE b.original_bill_id=? ORDER BY i.bill_id,i.id""", (bill_id,))]
    return {"header": {k: header[k] for k in allowed}, "lines": lines,
            "related": related, "related_lines": related_lines}


def ensure(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS bill_reversal_evidence(
        action_id TEXT PRIMARY KEY, bill_id INTEGER NOT NULL, kind TEXT NOT NULL,
        actor TEXT NOT NULL, device TEXT NOT NULL, counter TEXT NOT NULL,
        reason TEXT NOT NULL, request_hash TEXT NOT NULL, before_hash TEXT NOT NULL,
        before_json TEXT NOT NULL, result_json TEXT NOT NULL, created_at TEXT NOT NULL)""")
    conn.execute("""CREATE INDEX IF NOT EXISTS idx_reversal_bill
        ON bill_reversal_evidence(bill_id)""")
    for operation in ("UPDATE", "DELETE"):
        conn.execute(f"""CREATE TRIGGER IF NOT EXISTS reversal_no_{operation.lower()}
            BEFORE {operation} ON bill_reversal_evidence
            BEGIN SELECT RAISE(ABORT,'Reversal evidence is immutable'); END""")


def intent(version, bill_id, kind, reason, payload, confirmed_paise):
    """Bind a confirmed preview to the exact intended lines and amount."""
    return digest([version, bill_id, kind, reason, payload, confirmed_paise])


def verify_sale_journal(conn, prepared, to_paise):
    if prepared["action"] is None:
        return
    total = to_paise(prepared["before"]["header"]["total_amount"])
    rows = conn.execute("""SELECT j.id,COALESCE(SUM(l.debit_amount),0) AS debit,
        COALESCE(SUM(l.credit_amount),0) AS credit FROM journal_entries j
        LEFT JOIN journal_lines l ON l.journal_entry_id=j.id
        WHERE j.reference_type='sale' AND j.reference_id=? AND j.status='Posted'
        AND j.reversal_of_id IS NULL GROUP BY j.id""", (prepared["bill_id"],)).fetchall()
    if total <= 0 or len(rows) != 1 or rows[0]["debit"] != total or rows[0]["credit"] != total:
        raise ValueError("Original posted sale journal requires review.")


def prepare(conn, bill_id, kind, reason, created_by, payload, action=None):
    ensure(conn)
    if action is not None:
        required = ("id", "actor", "device", "counter", "version", "confirmed_paise", "intent_hash")
        if not isinstance(action, dict) or any(k not in action for k in required):
            raise ValueError("Incomplete reversal action.")
        if not isinstance(action["id"], str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", action["id"]):
            raise ValueError("Invalid reversal action identifier.")
        if any(not isinstance(action[k], str) or not 1 <= len(action[k]) <= 128
               for k in ("actor", "device", "counter")) or not str(reason or "").strip():
            raise ValueError("Reversal actor, device, counter and reason are required.")
        if type(action["confirmed_paise"]) is not int or action["confirmed_paise"] < 0:
            raise ValueError("Invalid confirmed amount.")
        if not re.fullmatch(r"[0-9a-f]{64}", str(action["version"])):
            raise ValueError("Invalid invoice version.")
        if action["actor"] != created_by or len(str(reason)) > 1000:
            raise ValueError("Reversal actor or reason is invalid.")
        expected_intent = intent(action["version"], bill_id, kind, reason, payload,
                                 action["confirmed_paise"])
        if action["intent_hash"] != expected_intent:
            raise ValueError("Confirmed preview does not match the reversal intent.")
        action_id = action["id"]
        actor, device, counter = (action[k] for k in ("actor", "device", "counter"))
    else:
        action_id = uuid.uuid4().hex
        actor, device, counter = created_by or "unknown", "", ""
    request_hash = digest([bill_id, kind, reason or "", created_by or "", payload, action])
    prior = conn.execute("SELECT request_hash,result_json FROM bill_reversal_evidence WHERE action_id=?",
                         (action_id,)).fetchone()
    if prior:
        if prior["request_hash"] != request_hash:
            raise ValueError("Reversal action identifier was reused with different data.")
        return {"replay": json.loads(prior["result_json"])}
    before = snapshot(conn, bill_id)
    if action is not None and digest(before) != action["version"]:
        raise ValueError("Invoice changed. Refresh the reversal preview.")
    return {"id": action_id, "actor": actor, "device": device, "counter": counter,
            "hash": request_hash, "before": before, "kind": kind, "bill_id": bill_id,
            "reason": reason or "", "action": action}


def confirm(prepared, amount_paise):
    action = prepared["action"]
    if action is not None and action["confirmed_paise"] != amount_paise:
        raise ValueError("Confirmed amount differs from the current reversal quote.")


def finish(conn, prepared, result, now):
    conn.execute("""INSERT INTO bill_reversal_evidence(action_id,bill_id,kind,actor,device,counter,
        reason,request_hash,before_hash,before_json,result_json,created_at)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (prepared["id"], prepared["bill_id"], prepared["kind"], prepared["actor"],
         prepared["device"], prepared["counter"], prepared["reason"], prepared["hash"],
         digest(prepared["before"]), encode(prepared["before"]), encode(result), now))
