"""Shows the offline-first flow: sell with no internet, then sync when it comes back."""
from shop.billing import create_bill
from shop.db import connect
from shop.inventory import add_product, get_product, restock
from shop.server import SyncServer
from shop.sync import pending_count, sync

conn = connect()
server = SyncServer()
add_product(conn, "p1", "Notebook", 250)
restock(conn, "p1", 10)

server.online = False
print("Internet is OFF")
create_bill(conn, [("p1", 2)])
create_bill(conn, [("p1", 3)])
print("Local stock:", get_product(conn, "p1")["stock"], "| waiting to sync:", pending_count(conn))

server.online = True
print("Internet is back, syncing...")
print("Sent", sync(conn, server), "events | waiting:", pending_count(conn))
print("Server stock:", server.stock("p1"))
