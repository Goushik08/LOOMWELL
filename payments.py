"""Sandbox payment gateway. Swap `charge` for Razorpay / Stripe / PayU in production.
Test values: card ending 0002 is declined; UPI IDs must contain '@'."""
import random, re


def charge(method: str, amount: float, details: dict):
    """Returns (status, txn_ref, message)."""
    ref = "TXN" + "".join(random.choices("0123456789ABCDEF", k=10))
    if method == "Cash on Delivery":
        return "COD Pending", ref, "Pay in cash when the parcel arrives."
    if method == "Card":
        n = re.sub(r"\D", "", details.get("card", ""))
        if len(n) != 16:
            return "Failed", ref, "Card number must be 16 digits."
        if n.endswith("0002"):
            return "Failed", ref, "Card declined by the issuing bank."
    elif method == "UPI":
        if not re.match(r"^[\w.\-]{2,}@[\w]{2,}$", details.get("upi", "")):
            return "Failed", ref, "Enter a valid UPI ID, for example name@bank."
    return "Paid", ref, "Payment received."
