"""Six collaborating agents built on the OpenAI Agents SDK.

Customer Support Agent  -> talks to the customer, decides what is needed, delegates to the Manager
Manager Agent           -> coordinates specialists, resolves conflicts, drafts the final answer
Order / Inventory / Payment / Delivery agents -> each owns its own tools (database access)
Sensitive actions (cancellation, refund) only create an Approval row; a human admin decides.
"""
import json
from dataclasses import dataclass, field
from datetime import date
from agents import Agent, Runner, RunContextWrapper, function_tool
import config, db, notify
from services import inr


@dataclass
class Ctx:
    session_id: str
    email: str
    name: str
    trace: list = field(default_factory=list)
    buffer: list = field(default_factory=list)

    def log(self, agent, event, detail):
        row = dict(ts=db.now(), session_id=self.session_id, agent=agent, event=event, detail=str(detail)[:900])
        self.trace.append(row)
        self.buffer.append(row)

    def flush(self):
        db.insert_many("AgentLogs", self.buffer)
        self.buffer = []


def _out(ctx, agent, tool, args, result):
    ctx.context.log(agent, f"tool:{tool}", f"args={args} -> {json.dumps(result, default=str)[:600]}")
    return json.dumps(result, default=str)


def _order(ctx, order_id):
    o = db.find("Orders", "order_id", str(order_id).strip().lstrip("#"))
    # customers can only ever see their own orders
    return o if o and o["customer_email"].lower() == ctx.context.email.lower() else None


# ---------------- Order Management Agent tools ----------------
@function_tool
def get_order_details(ctx: RunContextWrapper[Ctx], order_id: str) -> str:
    """Fetch full details and status of one order belonging to the current customer."""
    o = _order(ctx, order_id)
    if not o:
        return _out(ctx, "Order Agent", "get_order_details", order_id, {"error": "Order not found for this customer."})
    pending = [a["type"] for a in db.filter_("Approvals", order_id=o["order_id"], status="Pending")]
    r = dict(order_id=o["order_id"], status=o["status"], payment_status=o["payment_status"], total=o["total"],
             items=json.loads(o["items"]), address=o["address"], placed_at=o["created_at"], pending_approvals=pending,
             can_edit_address=o["status"] in ("Placed", "Confirmed", "Payment Failed"),
             can_request_cancellation=o["status"] not in ("Delivered", "Cancelled"))
    return _out(ctx, "Order Agent", "get_order_details", order_id, r)


@function_tool
def list_my_orders(ctx: RunContextWrapper[Ctx]) -> str:
    """List all orders of the current customer (use when no order number was given)."""
    rows = [dict(order_id=o["order_id"], status=o["status"], payment=o["payment_status"], total=o["total"], placed=o["created_at"])
            for o in db.filter_("Orders", customer_email=ctx.context.email.lower())]
    return _out(ctx, "Order Agent", "list_my_orders", "", rows or {"info": "No orders yet."})


@function_tool
def update_shipping_address(ctx: RunContextWrapper[Ctx], order_id: str, new_address: str) -> str:
    """Change the delivery address. Only allowed before the order is shipped."""
    o = _order(ctx, order_id)
    if not o:
        return _out(ctx, "Order Agent", "update_shipping_address", order_id, {"error": "Order not found."})
    if o["status"] not in ("Placed", "Confirmed", "Payment Failed"):
        return _out(ctx, "Order Agent", "update_shipping_address", order_id, {"error": f"Cannot change address when status is {o['status']}."})
    db.update("Orders", "order_id", o["order_id"], address=new_address, updated_at=db.now())
    return _out(ctx, "Order Agent", "update_shipping_address", order_id, {"ok": True, "new_address": new_address})


def _approval(ctx, agent, o, kind, reason):
    existing = [a for a in db.filter_("Approvals", order_id=o["order_id"], status="Pending") if a["type"] == kind]
    if existing:
        return {"status": "already_pending", "approval_id": existing[0]["approval_id"]}
    aid = "APR" + str(db.next_id("Approvals", "approval_id", 9001))
    amt = o["total"] if o["payment_status"] == "Paid" else "0"
    db.insert("Approvals", approval_id=aid, order_id=o["order_id"], type=kind, reason=reason, amount=amt, status="Pending",
              customer_email=o["customer_email"], created_at=db.now())
    ctx.context.log(agent, "human_approval_requested", f"{kind} for order {o['order_id']} ({aid}): {reason}")
    return {"status": "pending_human_approval", "approval_id": aid, "note": "A store manager must approve this. Nothing has been changed yet."}


@function_tool
def request_cancellation(ctx: RunContextWrapper[Ctx], order_id: str, reason: str) -> str:
    """Submit an order cancellation for HUMAN approval. Never cancels directly."""
    o = _order(ctx, order_id)
    if not o:
        return _out(ctx, "Order Agent", "request_cancellation", order_id, {"error": "Order not found."})
    if o["status"] in ("Delivered", "Cancelled"):
        return _out(ctx, "Order Agent", "request_cancellation", order_id, {"error": f"Order is already {o['status']}; cancellation not possible."})
    return _out(ctx, "Order Agent", "request_cancellation", order_id, _approval(ctx, "Order Agent", o, "Cancellation", reason))


# ---------------- Inventory Agent tools ----------------
def _match(q):
    q = q.lower().strip()
    return [p for p in db.rows("Products") if p["active"] != "FALSE" and (q == p["sku"].lower() or q in p["name"].lower() or q in p["category"].lower())]


@function_tool
def check_stock(ctx: RunContextWrapper[Ctx], product_query: str) -> str:
    """Check availability by SKU or product name/category."""
    res = [dict(sku=p["sku"], name=p["name"], price=p["price"], stock=int(p["stock"]), sizes=p["sizes"],
                availability="In stock" if int(p["stock"]) > 5 else ("Low stock" if int(p["stock"]) > 0 else "Out of stock")) for p in _match(product_query)]
    return _out(ctx, "Inventory Agent", "check_stock", product_query, res or {"info": "No matching product."})


@function_tool
def suggest_alternatives(ctx: RunContextWrapper[Ctx], sku_or_name: str) -> str:
    """Suggest in-stock alternatives from the same category, closest in price first."""
    base = (_match(sku_or_name) or [None])[0]
    if not base:
        return _out(ctx, "Inventory Agent", "suggest_alternatives", sku_or_name, {"info": "Product not found."})
    alts = [p for p in db.rows("Products") if p["category"] == base["category"] and p["sku"] != base["sku"]
            and int(p["stock"]) > 0 and p["active"] != "FALSE"]
    alts.sort(key=lambda p: abs(float(p["price"]) - float(base["price"])))
    res = [dict(sku=p["sku"], name=p["name"], price=p["price"], stock=p["stock"], sizes=p["sizes"]) for p in alts[:3]]
    return _out(ctx, "Inventory Agent", "suggest_alternatives", sku_or_name, res or {"info": "No in-stock alternatives in this category."})


# ---------------- Payment Verification Agent tools ----------------
@function_tool
def verify_payment(ctx: RunContextWrapper[Ctx], order_id: str) -> str:
    """Verify payment status, find failed transactions and flag problems."""
    o = _order(ctx, order_id)
    if not o:
        return _out(ctx, "Payment Agent", "verify_payment", order_id, {"error": "Order not found."})
    pays = db.filter_("Payments", order_id=o["order_id"])
    last = pays[-1] if pays else None
    flags = []
    if not pays:
        flags.append("No payment attempt recorded.")
    if last and last["status"] == "Failed":
        flags.append(f"Failed transaction {last['txn_ref']}: {last['message']}")
    if last and float(last["amount"]) != float(o["total"]):
        flags.append("Payment amount does not match order total.")
    if last and o["payment_status"] != last["status"] and o["payment_status"] not in ("Refunded",):
        flags.append(f"Order says '{o['payment_status']}' but latest transaction says '{last['status']}'.")
    if len([p for p in pays if p["status"] == "Failed"]) >= 2:
        flags.append("Multiple failed attempts.")
    r = dict(order_payment_status=o["payment_status"], order_total=o["total"], attempts=len(pays),
             latest_transaction=last, flags=flags)
    if flags:
        ctx.context.log("Payment Agent", "FLAG", "; ".join(flags))
    return _out(ctx, "Payment Agent", "verify_payment", order_id, r)


@function_tool
def request_refund(ctx: RunContextWrapper[Ctx], order_id: str, reason: str) -> str:
    """Submit a refund for HUMAN approval. Only for paid orders that are cancelled or delivered."""
    o = _order(ctx, order_id)
    if not o:
        return _out(ctx, "Payment Agent", "request_refund", order_id, {"error": "Order not found."})
    if o["payment_status"] != "Paid":
        return _out(ctx, "Payment Agent", "request_refund", order_id, {"error": f"Nothing to refund; payment status is {o['payment_status']}."})
    return _out(ctx, "Payment Agent", "request_refund", order_id, _approval(ctx, "Payment Agent", o, "Refund", reason))


# ---------------- Delivery Tracking Agent tools ----------------
@function_tool
def track_shipment(ctx: RunContextWrapper[Ctx], order_id: str) -> str:
    """Get carrier, tracking number, status, location and ETA; reports if the parcel is late."""
    o = _order(ctx, order_id)
    if not o:
        return _out(ctx, "Delivery Agent", "track_shipment", order_id, {"error": "Order not found."})
    s = db.find("Shipments", "order_id", o["order_id"])
    if not s:
        return _out(ctx, "Delivery Agent", "track_shipment", order_id, {"info": f"No shipment yet. Order status is {o['status']}."})
    late = 0
    if s["status"] not in ("Delivered", "Cancelled"):
        late = max((date.today() - date.fromisoformat(s["eta"])).days, 0)
    return _out(ctx, "Delivery Agent", "track_shipment", order_id, dict(s, delayed=late > 0, days_late=late))


# ---------------- Customer Support Agent tool ----------------
@function_tool
def log_ticket(ctx: RunContextWrapper[Ctx], intent: str, order_id: str, status: str, summary: str) -> str:
    """Record the outcome of the request and email the customer a confirmation.
    status must be one of: Resolved, Awaiting Human Approval, Escalated."""
    tid = "TKT" + str(db.next_id("Tickets", "ticket_id", 3001))
    db.insert("Tickets", ticket_id=tid, session_id=ctx.context.session_id, email=ctx.context.email, order_id=order_id,
              intent=intent, status=status, summary=summary, created_at=db.now())
    notify.send(ctx.context.email, f"Your support request {tid}" + (f" - order #{order_id}" if order_id else ""),
                "We've got your request", f"<p><b>Request:</b> {intent}</p><p><b>Status:</b> {status}</p><p>{summary}</p>")
    return _out(ctx, "Customer Support Agent", "log_ticket", f"{intent}/{status}", {"ticket_id": tid})


# ---------------- Agent wiring ----------------
def _delegate(target, label, name, desc):
    @function_tool(name_override=name, description_override=desc)
    async def _t(ctx: RunContextWrapper[Ctx], request: str) -> str:
        ctx.context.log(label, "delegated_task", request)
        r = await Runner.run(target, request, context=ctx.context, max_turns=8)
        ctx.context.log(label, "result", r.final_output)
        return str(r.final_output)
    return _t


_built = None


def build():
    global _built
    if _built:
        return _built
    m = config.MODEL
    order = Agent[Ctx](name="Order Management Agent", model=m, tools=[get_order_details, list_my_orders, update_shipping_address, request_cancellation],
        instructions="You handle order lookups and permitted order updates. Use tools only; never guess. Cancellations must go through request_cancellation (human approval). Report facts concisely, including item SKUs.")
    inv = Agent[Ctx](name="Inventory Management Agent", model=m, tools=[check_stock, suggest_alternatives],
        instructions="You check product availability and stock levels, and suggest in-stock alternatives (same category, similar price) when an item is unavailable. Facts only.")
    pay = Agent[Ctx](name="Payment Verification Agent", model=m, tools=[verify_payment, request_refund],
        instructions="You verify payments, identify failed transactions and flag problems. Refunds go through request_refund (human approval). If a customer says they were charged but our record says Failed, report that clearly and recommend the customer share their bank reference; a flag is logged for the team.")
    dlv = Agent[Ctx](name="Delivery Tracking Agent", model=m, tools=[track_shipment],
        instructions="You retrieve shipment info, delivery status and ETA. State clearly if the parcel is delayed and by how many days.")
    mgr = Agent[Ctx](name="Manager Agent", model=m, tools=[
        _delegate(order, "Manager → Order Agent", "consult_order_agent", "Ask the Order Management Agent about order details, updates, or cancellation requests."),
        _delegate(inv, "Manager → Inventory Agent", "consult_inventory_agent", "Ask the Inventory Agent about stock or alternatives."),
        _delegate(pay, "Manager → Payment Agent", "consult_payment_agent", "Ask the Payment Verification Agent about payment status, failures, or refunds."),
        _delegate(dlv, "Manager → Delivery Agent", "consult_delivery_agent", "Ask the Delivery Tracking Agent about shipment status and ETA."),
    ], instructions=(
        "You coordinate the specialist agents. Consult only the ones needed, then merge their findings into one clear answer. "
        "RESOLVE CONFLICTS: payment transaction records outrank the order's payment label; the shipment record outranks the order status for delivery questions; "
        "if sources disagree, say what is verified and what the team will double-check. "
        "Sensitive actions (cancellation, refund) are only SUBMITTED for human approval - make that explicit. "
        "Reply with a factual summary for the support agent: what was found, what actions were taken, what is pending."))
    sup = Agent[Ctx](name="Customer Support Agent", model=m, tools=[
        _delegate(mgr, "Support → Manager Agent", "escalate_to_manager", "Send the customer's request (with order number and intent) to the Manager Agent and get a verified summary back."),
        log_ticket],
        instructions=lambda ctx, agent: (
            f"You are the friendly support assistant for {config.BRAND}, an online clothing brand. Customer: {ctx.context.name} ({ctx.context.email}). "
            "Understand the request and identify the problem (order status, payment, cancellation, stock, delivery, returns). "
            "Always call escalate_to_manager for anything about orders, payments, stock or delivery - never invent facts. "
            "If the customer gives no order number, ask for it (or have the manager list their orders). "
            "Cancellations and refunds need a human manager: tell the customer the request has been submitted for approval and that they will get an email. "
            "After handling a request, call log_ticket once (Resolved / Awaiting Human Approval / Escalated). "
            "Write the final reply in a warm, concise tone, use ₹ for prices, and don't mention internal agents or tools."))
    _built = dict(support=sup)
    return _built


def chat(ctx: Ctx, history: list, message: str) -> str:
    if not config.get("OPENAI_API_KEY"):
        return "The assistant isn't configured yet - the store team needs to add an OpenAI API key."
    ctx.log("Customer Support Agent", "request_received", message)
    msgs = [{"role": h["role"], "content": h["content"]} for h in history[-20:]] + [{"role": "user", "content": message}]
    try:
        res = Runner.run_sync(build()["support"], msgs, context=ctx, max_turns=14)
        reply = str(res.final_output)
    except Exception as e:
        ctx.log("System", "error", repr(e))
        reply = "Sorry, I hit a problem while looking into that. Please try again in a moment."
    ctx.log("Customer Support Agent", "final_response", reply)
    now = db.now()
    db.insert_many("Conversations", [dict(ts=now, session_id=ctx.session_id, email=ctx.email, role="user", message=message),
                                     dict(ts=now, session_id=ctx.session_id, email=ctx.email, role="assistant", message=reply)])
    ctx.flush()
    return reply
