import json
import time
import uuid


def add_product(conn, product_id, name, price_cents):
    """Create a product with zero stock. Stock is added with restock()."""
    if price_cents < 0:
        raise ValueError("price must not be negative")
    with conn:
        conn.execute(
            "INSERT INTO products (id, name, price_cents, stock) VALUES (?, ?, ?, 0)",
            (product_id, name, price_cents),
        )


def set_price(conn, product_id, price_cents):
    """Change the price. Old bills keep the price they were sold at."""
    if price_cents < 0:
        raise ValueError("price must not be negative")
    with conn:
        cur = conn.execute(
            "UPDATE products SET price_cents = ? WHERE id = ?", (price_cents, product_id)
        )
        if cur.rowcount == 0:
            raise KeyError(product_id)


def restock(conn, product_id, qty, now=None):
    """Add stock locally and queue a 'restock' event for the server."""
    if qty <= 0:
        raise ValueError("restock quantity must be positive")
    event_id = str(uuid.uuid4())
    payload = {
        "event_id": event_id,
        "type": "restock",
        "product_id": product_id,
        "qty": qty,
        "created_at": now if now is not None else time.time(),
    }
    with conn:
        cur = conn.execute(
            "UPDATE products SET stock = stock + ? WHERE id = ?", (qty, product_id)
        )
        if cur.rowcount == 0:
            raise KeyError(product_id)
        conn.execute(
            "INSERT INTO outbox (event_id, type, payload) VALUES (?, 'restock', ?)",
            (event_id, json.dumps(payload)),
        )


def get_product(conn, product_id):
    row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    return dict(row) if row else None


def list_products(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM products ORDER BY id")]
