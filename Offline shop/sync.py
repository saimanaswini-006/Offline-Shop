import json


def pending_count(conn):
    return conn.execute("SELECT COUNT(*) FROM outbox WHERE synced = 0").fetchone()[0]


def push_outbox(conn, server):
    """Send queued events to the server, oldest first. Returns how many were sent.

    If the server is unreachable we stop and leave the rest queued (order is kept),
    and try again on the next sync.
    """
    pushed = 0
    rows = conn.execute(
        "SELECT seq, payload FROM outbox WHERE synced = 0 ORDER BY seq"
    ).fetchall()
    for row in rows:
        try:
            server.receive_event(json.loads(row["payload"]))   # 'accepted' or 'duplicate'
        except ConnectionError:
            with conn:
                conn.execute("UPDATE outbox SET attempts = attempts + 1 WHERE seq = ?", (row["seq"],))
            break
        with conn:
            conn.execute("UPDATE outbox SET synced = 1 WHERE seq = ?", (row["seq"],))
        pushed += 1
    return pushed


def refresh_stock(conn, server):
    """Pull the server's stock numbers (which include other devices' changes)."""
    for product in conn.execute("SELECT id FROM products").fetchall():
        server_stock = server.stock(product["id"])
        if server_stock is not None:
            with conn:
                conn.execute(
                    "UPDATE products SET stock = ? WHERE id = ?",
                    (max(server_stock, 0), product["id"]),
                )


def sync(conn, server):
    """Push everything queued; if nothing is left pending, refresh local stock."""
    pushed = push_outbox(conn, server)
    if pending_count(conn) == 0:
        try:
            refresh_stock(conn, server)
        except ConnectionError:
            pass
    return pushed
