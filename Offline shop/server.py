class SyncServer:
    """A simple in-memory reference server, used for tests and demos.

    Server stock = all restocks - all sales received. Events are idempotent: an event
    id that was already received is ignored, so a retry never double-counts.
    If a sale would push stock below zero, the sale is still accepted (the customer was
    already served) and the problem is recorded in `conflicts` for the shop owner.
    """

    def __init__(self):
        self.online = True
        self._stock = {}
        self._seen = set()
        self.accepted_order = []   # event ids in the order they were accepted
        self.conflicts = []        # oversold sales that need review

    def receive_event(self, event):
        if not self.online:
            raise ConnectionError("server unreachable")
        if event["event_id"] in self._seen:
            return "duplicate"

        if event["type"] == "bill":
            for item in event["items"]:
                pid = item["product_id"]
                self._stock[pid] = self._stock.get(pid, 0) - item["qty"]
                if self._stock[pid] < 0:
                    self.conflicts.append(
                        {
                            "bill_id": event["event_id"],
                            "product_id": pid,
                            "stock_after": self._stock[pid],
                        }
                    )
        elif event["type"] == "restock":
            pid = event["product_id"]
            self._stock[pid] = self._stock.get(pid, 0) + event["qty"]
        else:
            raise ValueError(f"unknown event type: {event['type']}")

        self._seen.add(event["event_id"])
        self.accepted_order.append(event["event_id"])
        return "accepted"

    def stock(self, product_id):
        if not self.online:
            raise ConnectionError("server unreachable")
        return self._stock.get(product_id)
