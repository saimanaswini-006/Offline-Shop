import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shop.billing import InsufficientStock, create_bill, get_bill
from shop.db import connect
from shop.inventory import add_product, get_product, restock, set_price
from shop.server import SyncServer
from shop.sync import pending_count, push_outbox, sync


def shop_with_stock(stock=10, price=250):
    conn = connect()
    add_product(conn, "p1", "Notebook", price)
    restock(conn, "p1", stock)
    return conn


class TestInventory(unittest.TestCase):
    def test_restock_adds_to_stock(self):
        conn = shop_with_stock(5)
        restock(conn, "p1", 3)
        self.assertEqual(get_product(conn, "p1")["stock"], 8)

    def test_restock_unknown_product_raises(self):
        conn = connect()
        with self.assertRaises(KeyError):
            restock(conn, "nope", 1)


class TestBilling(unittest.TestCase):
    def test_bill_total_and_stock(self):
        conn = shop_with_stock(10, 250)
        bill_id = create_bill(conn, [("p1", 2)])
        self.assertEqual(get_bill(conn, bill_id)["total_cents"], 500)
        self.assertEqual(get_product(conn, "p1")["stock"], 8)

    def test_insufficient_stock_changes_nothing(self):
        conn = shop_with_stock(1)
        queued_before = pending_count(conn)
        with self.assertRaises(InsufficientStock):
            create_bill(conn, [("p1", 2)])
        self.assertEqual(get_product(conn, "p1")["stock"], 1)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM bills").fetchone()[0], 0)
        self.assertEqual(pending_count(conn), queued_before)

    def test_repeated_lines_are_added_up_for_the_stock_check(self):
        conn = shop_with_stock(5)
        with self.assertRaises(InsufficientStock):
            create_bill(conn, [("p1", 3), ("p1", 3)])

    def test_old_bill_keeps_its_price(self):
        conn = shop_with_stock(10, 250)
        bill_id = create_bill(conn, [("p1", 1)])
        set_price(conn, "p1", 999)
        self.assertEqual(get_bill(conn, bill_id)["total_cents"], 250)


class TestSync(unittest.TestCase):
    def test_bills_are_saved_offline_and_synced_later(self):
        conn = shop_with_stock(10)
        server = SyncServer()
        server.online = False

        create_bill(conn, [("p1", 2)])
        create_bill(conn, [("p1", 3)])
        self.assertEqual(get_product(conn, "p1")["stock"], 5)   # works with no internet

        self.assertEqual(sync(conn, server), 0)                  # still offline
        self.assertEqual(pending_count(conn), 3)                 # 1 restock + 2 bills

        server.online = True
        self.assertEqual(sync(conn, server), 3)
        self.assertEqual(pending_count(conn), 0)
        self.assertEqual(server.stock("p1"), 5)
        self.assertEqual(get_product(conn, "p1")["stock"], 5)

    def test_failed_push_counts_attempts(self):
        conn = shop_with_stock(10)
        server = SyncServer()
        server.online = False
        push_outbox(conn, server)
        push_outbox(conn, server)
        attempts = conn.execute("SELECT attempts FROM outbox ORDER BY seq LIMIT 1").fetchone()[0]
        self.assertEqual(attempts, 2)

    def test_retry_does_not_double_count(self):
        conn = shop_with_stock(10)
        create_bill(conn, [("p1", 4)])
        server = SyncServer()
        push_outbox(conn, server)
        bill_event = json.loads(
            conn.execute("SELECT payload FROM outbox WHERE type = 'bill'").fetchone()[0]
        )
        self.assertEqual(server.receive_event(bill_event), "duplicate")
        self.assertEqual(server.stock("p1"), 6)

    def test_events_reach_the_server_in_order(self):
        conn = shop_with_stock(10)
        b1 = create_bill(conn, [("p1", 1)])
        b2 = create_bill(conn, [("p1", 1)])
        server = SyncServer()
        sync(conn, server)
        self.assertEqual(server.accepted_order[-2:], [b1, b2])

    def test_two_devices_overselling_is_flagged_not_lost(self):
        device1 = connect()
        device2 = connect()
        for conn in (device1, device2):
            add_product(conn, "p1", "Notebook", 250)
        restock(device1, "p1", 10)
        server = SyncServer()

        sync(device1, server)            # server stock = 10
        sync(device2, server)            # device 2 pulls stock = 10
        self.assertEqual(get_product(device2, "p1")["stock"], 10)

        create_bill(device1, [("p1", 6)])    # both sell while offline
        bill2 = create_bill(device2, [("p1", 6)])

        sync(device1, server)            # server stock = 4
        self.assertEqual(get_product(device1, "p1")["stock"], 4)
        sync(device2, server)            # server stock = -2 -> flagged
        self.assertEqual(
            server.conflicts,
            [{"bill_id": bill2, "product_id": "p1", "stock_after": -2}],
        )
        self.assertEqual(get_product(device2, "p1")["stock"], 0)


if __name__ == "__main__":
    unittest.main()
