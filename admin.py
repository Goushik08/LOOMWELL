import json
import pandas as pd
import streamlit as st
import config, db, services, ui
from services import inr

ui.inject()
db.backend()
st.title("Loomwell admin")

if not st.session_state.get("admin_ok"):
    pw = st.text_input("Admin password", type="password")
    if st.button("Sign in", type="primary"):
        if pw and pw == config.get("ADMIN_PASSWORD", "admin123"):
            st.session_state.admin_ok = True
            st.rerun()
        else:
            st.error("Incorrect password.")
    st.stop()

orders, products = db.rows("Orders"), db.rows("Products")
approvals, tickets = db.rows("Approvals"), db.rows("Tickets")
pending = [a for a in approvals if a["status"] == "Pending"]
low = [p for p in products if int(p["stock"]) <= 10 and p["active"] != "FALSE"]

d, ap, pr, inv, ordt, logs = st.tabs([f"Dashboard", f"Approvals ({len(pending)})", "Products", f"Inventory ({len(low)} low)", "Orders & shipping", "Agent logs"])

with d:
    k = st.columns(5)
    ui.kpi(k[0], len(orders), "Orders")
    ui.kpi(k[1], inr(sum(float(o["total"]) for o in orders if o["payment_status"] == "Paid")), "Paid revenue")
    ui.kpi(k[2], len(pending), "Awaiting your approval")
    ui.kpi(k[3], len(low), "Low or out of stock")
    ui.kpi(k[4], len([t for t in tickets if t["status"] != "Resolved"]), "Open support tickets")
    st.write("")
    a, b = st.columns(2)
    with a:
        st.subheader("Orders by status")
        if orders:
            st.bar_chart(pd.Series([o["status"] for o in orders]).value_counts())
    with b:
        st.subheader("Support resolution status")
        if tickets:
            st.bar_chart(pd.Series([t["status"] for t in tickets]).value_counts())
        else:
            st.caption("No support tickets yet.")
    st.subheader("Recent support tickets")
    if tickets:
        st.dataframe(pd.DataFrame(reversed(tickets))[["ticket_id", "created_at", "email", "order_id", "intent", "status", "summary"]], width="stretch", hide_index=True)
    st.caption(f"Data store: {db.MODE}")

with ap:
    if not pending:
        st.success("Nothing waiting. New cancellation and refund requests from the support chat will appear here.")
    for a in reversed(pending):
        o = db.find("Orders", "order_id", a["order_id"])
        with st.container(border=True):
            st.markdown(f"**{a['type']} · Order #{a['order_id']}** · {a['approval_id']} · requested {a['created_at']}")
            st.write(f"Customer: {o['customer_name']} ({o['customer_email']}) · Order {o['status']} · Payment {o['payment_status']} · Total {inr(o['total'])}")
            st.write(f"Reason: {a['reason']}")
            for it in json.loads(o["items"]):
                st.caption(f"{it['name']} ({it['size']}) × {it['qty']}")
            note = st.text_input("Note to customer (optional)", key=f"n{a['approval_id']}")
            c1, c2, _ = st.columns([1, 1, 4])
            if c1.button("Approve", key=f"y{a['approval_id']}", type="primary"):
                services.apply_approval(a["approval_id"], True, note); st.rerun()
            if c2.button("Reject", key=f"x{a['approval_id']}"):
                services.apply_approval(a["approval_id"], False, note); st.rerun()
    st.subheader("Decision history")
    done = [a for a in approvals if a["status"] != "Pending"]
    if done:
        st.dataframe(pd.DataFrame(reversed(done)), width="stretch", hide_index=True)

with pr:
    st.subheader("Add a product")
    with st.form("addp", clear_on_submit=True):
        c1, c2 = st.columns(2)
        name = c1.text_input("Name")
        cat = c2.selectbox("Category", ["T-Shirts", "Shirts", "Bottoms", "Outerwear", "Knitwear", "Accessories"])
        c3, c4, c5 = st.columns(3)
        price = c3.number_input("Price (₹)", 0, 100000, 999, 50)
        stock = c4.number_input("Stock", 0, 10000, 20)
        sizes = c5.text_input("Sizes (comma separated)", "S,M,L,XL")
        img = st.text_input("Image URL (optional)")
        desc = st.text_area("Description", height=80)
        if st.form_submit_button("Add product", type="primary"):
            if name.strip():
                sku = f"LW-{db.next_id('Products', 'sku', 1001)}"
                db.insert("Products", sku=sku, name=name.strip(), category=cat, price=price, stock=stock,
                          sizes=sizes.replace(" ", ""), image=img.strip(), description=desc.strip(), active="TRUE")
                st.success(f"Added {name} as {sku}."); st.rerun()
            else:
                st.error("Enter a product name.")
    st.subheader("Edit a product")
    if products:
        sel = st.selectbox("Product", products, format_func=lambda p: f"{p['sku']} · {p['name']}")
        c1, c2, c3 = st.columns(3)
        np_ = c1.number_input("Price (₹)", 0, 100000, int(float(sel["price"])), 50, key=f"p{sel['sku']}")
        ns = c2.number_input("Stock", 0, 10000, int(sel["stock"]), key=f"s{sel['sku']}")
        act = c3.checkbox("Visible in store", sel["active"] != "FALSE", key=f"v{sel['sku']}")
        if st.button("Save changes", type="primary"):
            db.update("Products", "sku", sel["sku"], price=np_, stock=ns, active="TRUE" if act else "FALSE"); st.success("Saved."); st.rerun()

with inv:
    df = pd.DataFrame(products)[["sku", "name", "category", "price", "stock", "sizes", "active"]]
    df["stock"] = df["stock"].astype(int)
    df["level"] = df["stock"].apply(lambda s: "Out of stock" if s == 0 else ("Low" if s <= 10 else "OK"))
    st.dataframe(df.sort_values("stock"), width="stretch", hide_index=True)
    st.bar_chart(df.set_index("name")["stock"])

with ordt:
    if orders:
        st.dataframe(pd.DataFrame(reversed(orders)).drop(columns=["items"]), width="stretch", hide_index=True)
        sel = st.selectbox("Update shipment for order", [o["order_id"] for o in reversed(orders)])
        s = db.find("Shipments", "order_id", sel)
        if not s:
            st.info("This order has no shipment yet (payment not confirmed).")
        else:
            stages = ["Label Created", "Shipped", "In Transit", "Out for Delivery", "Delivered"]
            c1, c2, c3 = st.columns(3)
            ns = c1.selectbox("Status", stages, index=stages.index(s["status"]) if s["status"] in stages else 0)
            loc = c2.text_input("Last location", s["last_location"])
            eta = c3.text_input("ETA (YYYY-MM-DD)", s["eta"])
            if st.button("Update shipment", type="primary"):
                db.update("Shipments", "order_id", sel, status=ns, last_location=loc, eta=eta, updated_at=db.now())
                o = db.find("Orders", "order_id", sel)
                if ns in ("Shipped", "In Transit", "Out for Delivery", "Delivered") and o["status"] != "Cancelled":
                    db.update("Orders", "order_id", sel, status="Shipped" if ns in ("Shipped", "In Transit") else ns, updated_at=db.now())
                    import notify
                    notify.send(o["customer_email"], f"Order #{sel}: {ns}", f"Your order is {ns.lower()}",
                                f"<p>Order #{sel} · {s['carrier']} {s['tracking_no']}<br>Latest location: {loc}<br>Expected by {eta}.</p>")
                st.success("Updated."); st.rerun()
    else:
        st.info("No orders yet.")

with logs:
    st.subheader("Agent execution logs")
    L = db.rows("AgentLogs")
    if L:
        sess = st.selectbox("Session", ["All"] + sorted({l["session_id"] for l in L}))
        view = [l for l in L if sess == "All" or l["session_id"] == sess]
        st.dataframe(pd.DataFrame(reversed(view)), width="stretch", hide_index=True)
    else:
        st.caption("No agent activity yet.")
    st.subheader("Conversation history")
    C = db.rows("Conversations")
    if C:
        st.dataframe(pd.DataFrame(reversed(C)), width="stretch", hide_index=True)
    st.subheader("Email notifications")
    N = db.rows("Notifications")
    if N:
        st.dataframe(pd.DataFrame(reversed(N)), width="stretch", hide_index=True)
