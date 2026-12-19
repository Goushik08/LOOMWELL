import html, json, re, uuid
import streamlit as st
import db, services, ui, agents_app
from services import inr

ui.inject()
ss = st.session_state
ss.setdefault("cart", [])
ss.setdefault("user", None)
ss.setdefault("chat", [])
ss.setdefault("sid", uuid.uuid4().hex[:10])
db.backend()

# ---------------- sidebar: sign in ----------------
with st.sidebar:
    st.markdown("### Your account")
    if ss.user:
        st.write(f"**{ss.user['name']}**  \n{ss.user['email']}")
        if st.button("Sign out"):
            ss.user, ss.chat = None, []
            st.rerun()
    else:
        with st.form("signin"):
            n = st.text_input("Full name")
            e = st.text_input("Email")
            p = st.text_input("Phone")
            if st.form_submit_button("Continue", width="stretch"):
                if n.strip() and re.match(r"^[^@\s]+@[^@\s]+\.\w+$", e.strip()) and len(re.sub(r"\D", "", p)) >= 10:
                    ss.user = dict(name=n.strip(), email=e.strip().lower(), phone=p.strip())
                    st.rerun()
                else:
                    st.error("Enter your name, a valid email and a 10-digit phone number.")
    st.caption(f"Data store: {db.MODE}")

st.markdown("""<div class="hero"><h1>Everyday clothing, cut to last.</h1>
<p>Heavyweight cotton, honest fits and fabrics that get better with wear.</p>
<div class="perks">Free delivery above ₹1,999 &nbsp;|&nbsp; Delivery in 3-5 days &nbsp;|&nbsp; Support chat 24×7</div></div>""", unsafe_allow_html=True)

bag_n = sum(c["qty"] for c in ss.cart)
t_shop, t_bag, t_orders, t_chat = st.tabs(["Shop", f"Bag ({bag_n})", "My orders", "Support chat"])

# ---------------- Shop ----------------
with t_shop:
    prods = [p for p in db.rows("Products") if p["active"] != "FALSE"]
    c1, c2, c3 = st.columns([3, 2, 2])
    q = c1.text_input("Search", placeholder="Search tees, denim, jackets...", label_visibility="collapsed")
    cats = c2.multiselect("Category", sorted({p["category"] for p in prods}), placeholder="All categories", label_visibility="collapsed")
    sort = c3.selectbox("Sort", ["Featured", "Price: low to high", "Price: high to low"], label_visibility="collapsed")
    if q:
        prods = [p for p in prods if q.lower() in (p["name"] + p["category"] + p["description"]).lower()]
    if cats:
        prods = [p for p in prods if p["category"] in cats]
    if sort != "Featured":
        prods.sort(key=lambda p: float(p["price"]), reverse=sort.endswith("high"))
    if not prods:
        st.info("No products match your filters. Clear the search to see everything.")
    cols = st.columns(3)
    for i, p in enumerate(prods):
        stock = int(p["stock"])
        img = p["image"] or ui.placeholder(p["name"], p["category"])
        tag = ui.badge("Out of stock") if stock <= 0 else (f'<span class="badge a">Only {stock} left</span>' if stock <= 5 else "")
        with cols[i % 3]:
            st.markdown(f"""<div class="pcard"><img src="{html.escape(img)}" alt="{html.escape(p['name'])}"><div class="pbody">
<div class="pcat">{html.escape(p['category'])}</div><div class="pname">{html.escape(p['name'])}</div>
<div class="pdesc">{html.escape(p['description'])}</div><div class="price">{inr(p['price'])} {tag}</div></div></div>""", unsafe_allow_html=True)
            a, b = st.columns(2)
            size = a.selectbox("Size", p["sizes"].split(","), key=f"s{p['sku']}", label_visibility="collapsed")
            qty = b.number_input("Qty", 1, max(stock, 1), 1, key=f"q{p['sku']}", label_visibility="collapsed")
            if st.button("Add to bag", key=f"a{p['sku']}", disabled=stock <= 0, width="stretch"):
                ex = next((c for c in ss.cart if c["sku"] == p["sku"] and c["size"] == size), None)
                if ex:
                    ex["qty"] = min(ex["qty"] + qty, stock)
                else:
                    ss.cart.append(dict(sku=p["sku"], size=size, qty=int(qty)))
                st.toast(f"Added {p['name']} to your bag")
                st.rerun()
            st.write("")

# ---------------- Bag & checkout ----------------
with t_bag:
    if not ss.cart:
        st.info("Your bag is empty. Pick something from the Shop tab.")
    else:
        sub = 0
        for idx, c in enumerate(list(ss.cart)):
            p = db.find("Products", "sku", c["sku"])
            line = float(p["price"]) * c["qty"]
            sub += line
            a, b, d = st.columns([6, 2, 1])
            a.markdown(f"**{p['name']}**  \nSize {c['size']} · Qty {c['qty']}")
            b.markdown(f"**{inr(line)}**")
            if d.button("Remove", key=f"rm{idx}"):
                ss.cart.pop(idx)
                st.rerun()
        ship = 0 if sub >= services.FREE_SHIP_ABOVE else services.SHIP_FEE
        st.markdown(f"Subtotal **{inr(sub)}** · Delivery **{'Free' if not ship else inr(ship)}** · Total **{inr(sub + ship)}**")
        st.divider()
        if not ss.user:
            st.warning("Sign in from the sidebar to check out.")
        else:
            st.subheader("Delivery and payment")
            method = st.radio("Payment method", ["Card", "UPI", "Net Banking", "Cash on Delivery"], horizontal=True)
            with st.form("checkout"):
                addr = st.text_area("Delivery address", placeholder="House / street, area")
                c1, c2 = st.columns(2)
                city, pin = c1.text_input("City"), c2.text_input("PIN code")
                det = {}
                if method == "Card":
                    det["card"] = st.text_input("Card number", placeholder="16 digits (test: ends 0002 is declined)")
                elif method == "UPI":
                    det["upi"] = st.text_input("UPI ID", placeholder="name@bank")
                elif method == "Net Banking":
                    st.selectbox("Bank", ["HDFC Bank", "ICICI Bank", "SBI", "Axis Bank", "Kotak"])
                go = st.form_submit_button(f"Pay {inr(sub + ship)}" if method != "Cash on Delivery" else "Place order", type="primary")
            if go:
                if len(addr.strip()) < 8 or not city.strip() or not re.fullmatch(r"\d{6}", pin.strip()):
                    st.error("Enter your full address, city and a 6-digit PIN code.")
                else:
                    try:
                        oid, status, msg = services.place_order(ss.user, ss.cart, f"{addr.strip()}, {city.strip()} - {pin.strip()}", method, det)
                        if status in ("Paid", "COD Pending"):
                            ss.cart = []
                            st.success(f"Order #{oid} confirmed. A confirmation email is on its way to {ss.user['email']}.")
                        else:
                            ss.cart = []
                            st.error(f"Order #{oid} was created but payment failed: {msg} Retry from My orders.")
                    except ValueError as e:
                        st.error(str(e))

# ---------------- My orders ----------------
with t_orders:
    if not ss.user:
        st.info("Sign in to see your orders.")
    else:
        mine = list(reversed(db.filter_("Orders", customer_email=ss.user["email"])))
        if not mine:
            st.info("You haven't placed an order yet.")
        for o in mine:
            with st.expander(f"Order #{o['order_id']} · {inr(o['total'])} · {o['created_at'][:10]}"):
                st.markdown(f"{ui.badge(o['status'])} {ui.badge(o['payment_status'])}", unsafe_allow_html=True)
                for it in json.loads(o["items"]):
                    st.write(f"• {it['name']} ({it['size']}) × {it['qty']} - {inr(it['price'] * it['qty'])}")
                st.write(f"**Delivering to:** {o['address']}")
                s = db.find("Shipments", "order_id", o["order_id"])
                if s:
                    st.write(f"**Shipment:** {s['carrier']} · {s['tracking_no']} · {s['status']} · {s['last_location']} · ETA {s['eta']}")
                for a in db.filter_("Approvals", order_id=o["order_id"]):
                    st.markdown(f"{a['type']} request: {ui.badge(a['status'])}", unsafe_allow_html=True)
                if o["status"] == "Payment Failed":
                    with st.form(f"retry{o['order_id']}"):
                        m = st.selectbox("Pay with", ["Card", "UPI", "Cash on Delivery"])
                        v = st.text_input("Card number or UPI ID")
                        if st.form_submit_button("Retry payment", type="primary"):
                            stt, msg = services.pay_order(o["order_id"], m, {"card": v, "upi": v})
                            (st.success if stt in ("Paid", "COD Pending") else st.error)(msg)
                            st.rerun()

# ---------------- Support chat ----------------
with t_chat:
    if not ss.user:
        st.info("Sign in from the sidebar to chat with our support team.")
    else:
        st.caption("Ask about an order, payment, stock or delivery. Cancellations and refunds are reviewed by a store manager.")
        quick = {"Where is my order?": "Where is my order #10001?", "Payment shows failed": "I paid for my order, but the payment status shows failed.",
                 "Cancel my order": "I want to cancel my order.", "Item unavailable": "The product I ordered is unavailable. Can you suggest an alternative?",
                 "Order delayed": "My order is delayed. Can you check the delivery status?"}
        qc = st.columns(len(quick))
        for col, (label, text) in zip(qc, quick.items()):
            if col.button(label, width="stretch"):
                ss.queued = text
        for m in ss.chat:
            with st.chat_message(m["role"]):
                st.markdown(m["content"])
        prompt = st.chat_input("Type your question...") or ss.pop("queued", None)
        if prompt:
            ss.chat.append({"role": "user", "content": prompt})
            with st.chat_message("user"):
                st.markdown(prompt)
            ctx = agents_app.Ctx(session_id=ss.sid, email=ss.user["email"], name=ss.user["name"])
            with st.chat_message("assistant"):
                with st.spinner("Our team is checking this for you..."):
                    reply = agents_app.chat(ctx, ss.chat[:-1], prompt)
                st.markdown(reply)
                with st.expander("What the agents did"):
                    for t in ctx.trace:
                        st.caption(f"**{t['agent']}** · {t['event']} · {t['detail'][:220]}")
            ss.chat.append({"role": "assistant", "content": reply})
