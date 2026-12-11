import json
import time
import uuid


class InsufficientStock(Exception):
    pass


def create_bill(conn, items, now=None):
    """Create a bill from [(product_id, qty), ...].

    Works with no internet: the bill is saved locally, stock is reduced, and the bill
    is queued in the outbox so it can be sent to the server later. Everything happens
    in one transaction, so a failed bill changes nothing.
    """
    if not items:
        raise ValueError("a bill needs at least one item")

    wanted = {}
    for product_id, qty in items:
        if qty <= 0:
            raise ValueError("quantity must be positive")
        wanted[product_id] = wanted.get(product_id, 0) + qty

    lines = []
    total = 0
    for product_id, qty in wanted.items():
        row = conn.execute(
            "SELECT price_cents, stock FROM products WHERE id = ?", (product_id,)
        ).fetchone()
        if row is None:
            raise KeyError(product_id)
        if row["stock"] < qty:
            raise InsufficientStock(f"{product_id}: have {row['stock']}, need {qty}")
        lines.append({"product_id": product_id, "qty": qty, "price_cents": row["price_cents"]})
        total += qty * row["price_cents"]

    bill_id = str(uuid.uuid4())
    created_at = now if now is not None else time.time()
    event = {
        "event_id": bill_id,
        "type": "bill",
        "created_at": created_at,
        "total_cents": total,
        "items": lines,
    }

    with conn:
        conn.execute(
            "INSERT INTO bills (id, created_at, total_cents) VALUES (?, ?, ?)",
            (bill_id, created_at, total),
        )
        for line in lines:
            conn.execute(
                "INSERT INTO bill_items (bill_id, product_id, qty, price_cents) VALUES (?, ?, ?, ?)",
                (bill_id, line["product_id"], line["qty"], line["price_cents"]),
            )
            conn.execute(
                "UPDATE products SET stock = stock - ? WHERE id = ?",
                (line["qty"], line["product_id"]),
            )
        conn.execute(
            "INSERT INTO outbox (event_id, type, payload) VALUES (?, 'bill', ?)",
            (bill_id, json.dumps(event)),
        )
    return bill_id


def get_bill(conn, bill_id):
    bill = conn.execute("SELECT * FROM bills WHERE id = ?", (bill_id,)).fetchone()
    if bill is None:
        return None
    items = conn.execute(
        "SELECT product_id, qty, price_cents FROM bill_items WHERE bill_id = ?", (bill_id,)
    ).fetchall()
    result = dict(bill)
    result["items"] = [dict(i) for i in items]
    return result
