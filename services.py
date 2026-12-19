"""Business logic shared by the storefront, the admin console and the agents' tools."""
import json, random
from datetime import date, timedelta
import db, payments, notify

FREE_SHIP_ABOVE, SHIP_FEE = 1999, 99
CARRIERS = ["Delhivery", "Blue Dart", "Ecom Express", "India Post"]


def inr(x) -> str:
    return f"₹{float(x):,.0f}"


def items_html(items):
    return "<ul>" + "".join(f"<li>{i['name']} ({i['size']}) × {i['qty']} - {inr(i['price'] * i['qty'])}</li>" for i in items) + "</ul>"


def place_order(user: dict, cart: list, address: str, method: str, details: dict):
    need = {}
    for c in cart:
        need[c["sku"]] = need.get(c["sku"], 0) + c["qty"]
    for sku, q in need.items():
        p = db.find("Products", "sku", sku)
        if not p or p["active"] == "FALSE":
            raise ValueError("An item in your bag is no longer available.")
        if int(p["stock"]) < q:
            raise ValueError(f"Only {p['stock']} left of {p['name']}.")
    items = []
    for c in cart:
        p = db.find("Products", "sku", c["sku"])
        items.append(dict(sku=p["sku"], name=p["name"], size=c["size"], qty=c["qty"], price=float(p["price"])))
    subtotal = sum(i["price"] * i["qty"] for i in items)
    total = subtotal + (0 if subtotal >= FREE_SHIP_ABOVE else SHIP_FEE)
    oid = str(db.next_id("Orders", "order_id", 10001))
    for sku, q in need.items():
        p = db.find("Products", "sku", sku)
        db.update("Products", "sku", sku, stock=int(p["stock"]) - q)
    db.insert("Orders", order_id=oid, customer_email=user["email"].lower(), customer_name=user["name"],
              phone=user["phone"], address=address, items=json.dumps(items), total=total, status="Placed",
              payment_status="Pending", created_at=db.now(), updated_at=db.now())
    status, msg = pay_order(oid, method, details)
    return oid, status, msg


def pay_order(oid: str, method: str, details: dict):
    o = db.find("Orders", "order_id", oid)
    status, ref, msg = payments.charge(method, float(o["total"]), details)
    pid = "PAY" + str(db.next_id("Payments", "payment_id", 5001))
    db.insert("Payments", payment_id=pid, order_id=oid, method=method, amount=o["total"], status=status,
              txn_ref=ref, message=msg, created_at=db.now())
    items = json.loads(o["items"])
    if status in ("Paid", "COD Pending"):
        db.update("Orders", "order_id", oid, status="Confirmed", payment_status=status, updated_at=db.now())
        _ensure_shipment(oid)
        notify.send(o["customer_email"], f"Order #{oid} confirmed", f"Thanks, {o['customer_name']}! Order #{oid} is confirmed",
                    items_html(items) + f"<p><b>Total:</b> {inr(o['total'])} ({status})<br><b>Delivering to:</b> {o['address']}</p>")
    else:
        db.update("Orders", "order_id", oid, status="Payment Failed", payment_status="Failed", updated_at=db.now())
        notify.send(o["customer_email"], f"Payment failed for order #{oid}", "Your payment didn't go through",
                    f"<p>{msg}</p><p>Your items are reserved. Open <b>My orders</b> and choose <b>Retry payment</b> to complete order #{oid}.</p>")
    return status, msg


def _ensure_shipment(oid):
    if db.find("Shipments", "order_id", oid):
        return
    db.insert("Shipments", order_id=oid, carrier=random.choice(CARRIERS), tracking_no="LW" + str(random.randint(10**9, 10**10 - 1)),
              status="Label Created", eta=str(date.today() + timedelta(days=5)), last_location="Warehouse - Chennai", updated_at=db.now())


def restock(order):
    for i in json.loads(order["items"]):
        p = db.find("Products", "sku", i["sku"])
        if p:
            db.update("Products", "sku", i["sku"], stock=int(p["stock"]) + i["qty"])


def apply_approval(approval_id: str, approve: bool, note: str = ""):
    a = db.find("Approvals", "approval_id", approval_id)
    if not a or a["status"] != "Pending":
        return "Already decided."
    o = db.find("Orders", "order_id", a["order_id"])
    db.update("Approvals", "approval_id", approval_id, status="Approved" if approve else "Rejected",
              decided_at=db.now(), admin_note=note)
    for t in db.filter_("Tickets", order_id=a["order_id"], status="Awaiting Human Approval"):
        db.update("Tickets", "ticket_id", t["ticket_id"], status="Resolved")
    kind = a["type"]
    if approve:
        if kind == "Cancellation":
            db.update("Orders", "order_id", o["order_id"], status="Cancelled", updated_at=db.now())
            db.update("Shipments", "order_id", o["order_id"], status="Cancelled", updated_at=db.now())
            restock(o)
        if o["payment_status"] == "Paid":
            db.update("Orders", "order_id", o["order_id"], payment_status="Refunded", updated_at=db.now())
            for p in db.filter_("Payments", order_id=o["order_id"], status="Paid"):
                db.update("Payments", "payment_id", p["payment_id"], status="Refunded")
        body = f"<p>Your {kind.lower()} request for order #{o['order_id']} was <b>approved</b>.</p>"
        if o["payment_status"] == "Paid":
            body += f"<p>A refund of {inr(o['total'])} has been started to your original payment method (5-7 business days).</p>"
    else:
        body = f"<p>We couldn't approve the {kind.lower()} request for order #{o['order_id']}.</p>"
    if note:
        body += f"<p><b>Note from our team:</b> {note}</p>"
    notify.send(o["customer_email"], f"Update on your {kind.lower()} request - order #{o['order_id']}",
                f"{kind} request {'approved' if approve else 'declined'}", body)
    return "Approved" if approve else "Rejected"
