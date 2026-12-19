"""Data layer. Google Sheets when GOOGLE_SHEET_ID is set, otherwise local CSV files.
Every value is handled as a string; cast where needed."""
import csv, os, threading, time
from datetime import datetime
import config

SCHEMA = {
    "Products": ["sku", "name", "category", "price", "stock", "sizes", "image", "description", "active"],
    "Orders": ["order_id", "customer_email", "customer_name", "phone", "address", "items", "total",
               "status", "payment_status", "created_at", "updated_at"],
    "Payments": ["payment_id", "order_id", "method", "amount", "status", "txn_ref", "message", "created_at"],
    "Shipments": ["order_id", "carrier", "tracking_no", "status", "eta", "last_location", "updated_at"],
    "Approvals": ["approval_id", "order_id", "type", "reason", "amount", "status", "customer_email",
                  "created_at", "decided_at", "admin_note"],
    "Tickets": ["ticket_id", "session_id", "email", "order_id", "intent", "status", "summary", "created_at"],
    "Conversations": ["ts", "session_id", "email", "role", "message"],
    "AgentLogs": ["ts", "session_id", "agent", "event", "detail"],
    "Notifications": ["ts", "to", "subject", "status"],
}
_lock = threading.RLock()
MODE = "local"


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _clean(row: dict, sheet: str) -> dict:
    return {c: ("" if row.get(c) is None else str(row.get(c))) for c in SCHEMA[sheet]}


def _retry(fn, tries=4):
    """Retry transient network / quota errors from Google (dropped connections, 429, 5xx)."""
    import requests
    for i in range(tries):
        try:
            return fn()
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
            if i == tries - 1:
                raise
            time.sleep(1.5 * (i + 1))
        except Exception as e:
            code = getattr(getattr(e, "response", None), "status_code", None)
            if code in (429, 500, 502, 503, 504) and i < tries - 1:
                time.sleep(2 * (i + 1))
                continue
            raise


class LocalBackend:
    def __init__(self, folder="data"):
        self.folder = folder
        os.makedirs(folder, exist_ok=True)

    def _p(self, s):
        return os.path.join(self.folder, f"{s}.csv")

    def read(self, s):
        if not os.path.exists(self._p(s)):
            return []
        with open(self._p(s), newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def _write(self, s, rows):
        with open(self._p(s), "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=SCHEMA[s])
            w.writeheader()
            w.writerows(rows)

    def append(self, s, rows):
        self._write(s, self.read(s) + rows)

    def update(self, s, key, val, changes):
        rows, hit = self.read(s), False
        for r in rows:
            if r[key] == val:
                r.update(changes); hit = True
        if hit:
            self._write(s, rows)
        return hit


class SheetsBackend:
    TTL = 12  # seconds - keeps us under the Sheets read quota

    def __init__(self):
        import gspread
        sa = config.get("GOOGLE_SERVICE_ACCOUNT_FILE", "loomwell_service_account.json")
        self.sh = _retry(lambda: gspread.service_account(filename=sa).open_by_key(config.get("GOOGLE_SHEET_ID")))
        existing = {w.title: w for w in _retry(self.sh.worksheets)}
        self.ws, self.cache = {}, {}
        for name, cols in SCHEMA.items():
            ws = existing.get(name) or _retry(lambda: self.sh.add_worksheet(title=name, rows=1000, cols=len(cols)))
            if not _retry(lambda: ws.row_values(1)):
                _retry(lambda: ws.append_row(cols, value_input_option="RAW"))
            self.ws[name] = ws

    def read(self, s, fresh=False):
        c = self.cache.get(s)
        if c and not fresh and time.time() - c[0] < self.TTL:
            return [dict(r) for r in c[1]]
        try:
            raw = _retry(lambda: self.ws[s].get_all_records(numericise_ignore=["all"]))
        except Exception:
            if c:  # serve the last good copy rather than crash the page
                return [dict(r) for r in c[1]]
            raise
        rows = [{k: ("" if v is None else str(v)) for k, v in r.items()} for r in raw]
        self.cache[s] = (time.time(), rows)
        return [dict(r) for r in rows]

    def append(self, s, rows):
        data = [[r[c] for c in SCHEMA[s]] for r in rows]
        _retry(lambda: self.ws[s].append_rows(data, value_input_option="RAW"))
        self.cache.pop(s, None)

    def update(self, s, key, val, changes):
        rows, hit = self.read(s, fresh=True), False
        for i, r in enumerate(rows):
            if r[key] == val:
                r.update(changes)
                vals = [[r[c] for c in SCHEMA[s]]]
                _retry(lambda i=i, vals=vals: self.ws[s].update(range_name=f"A{i + 2}", values=vals, value_input_option="RAW"))
                hit = True
        self.cache.pop(s, None)
        return hit


_backend = None


def backend():
    global _backend, MODE
    with _lock:
        if _backend is None:
            if config.get("GOOGLE_SHEET_ID"):
                try:
                    _backend, MODE = SheetsBackend(), "Google Sheets"
                except Exception as e:  # fall back so the app still runs
                    print("Google Sheets unavailable:", e)
                    _backend, MODE = LocalBackend(), f"Local CSV (Sheets error: {type(e).__name__}: {str(e)[:120]})"
            else:
                _backend, MODE = LocalBackend(), "Local CSV"
            _seed()
        return _backend


def rows(sheet):
    return backend().read(sheet)


def find(sheet, key, val):
    val = str(val).strip()
    return next((r for r in rows(sheet) if r[key] == val), None)


def filter_(sheet, **kw):
    return [r for r in rows(sheet) if all(r.get(k) == str(v) for k, v in kw.items())]


def insert(sheet, **row):
    backend().append(sheet, [_clean(row, sheet)])


def insert_many(sheet, items):
    if items:
        backend().append(sheet, [_clean(r, sheet) for r in items])


def update(sheet, key, val, **changes):
    return backend().update(sheet, key, str(val), {k: str(v) for k, v in changes.items()})


def next_id(sheet, col, start):
    nums = [int("".join(ch for ch in r[col] if ch.isdigit()) or 0) for r in rows(sheet)]
    return max(nums + [start - 1]) + 1


def _seed():
    if _backend.read("Products"):
        return
    P = [
        ("Essential Cotton Tee", "T-Shirts", 799, 60, "S,M,L,XL", "Heavyweight 220gsm combed cotton, relaxed fit."),
        ("Oversized Graphic Tee", "T-Shirts", 1199, 40, "S,M,L,XL", "Drop shoulder, soft-hand screen print."),
        ("Linen Resort Shirt", "Shirts", 1899, 25, "S,M,L,XL", "Breathable pure linen with a camp collar."),
        ("Oxford Button-Down", "Shirts", 1699, 30, "S,M,L,XL", "Classic oxford weave, tailored through the body."),
        ("Tapered Stretch Chinos", "Bottoms", 2199, 35, "28,30,32,34,36", "Four-way stretch, mid rise, tapered leg."),
        ("Relaxed Fit Denim", "Bottoms", 2699, 20, "28,30,32,34,36", "12oz indigo denim, straight relaxed cut."),
        ("Everyday Fleece Hoodie", "Outerwear", 2499, 45, "S,M,L,XL", "Brushed-back fleece, kangaroo pocket."),
        ("Quilted Bomber Jacket", "Outerwear", 4299, 12, "S,M,L,XL", "Water-repellent shell with recycled fill."),
        ("Merino Crew Sweater", "Knitwear", 3299, 18, "S,M,L,XL", "Fine-gauge merino, machine washable."),
        ("Studio Joggers", "Bottoms", 1599, 50, "S,M,L,XL", "French terry, tapered, zip pockets."),
        ("Pique Polo", "T-Shirts", 1299, 0, "S,M,L,XL", "Textured cotton pique, two-button placket."),
        ("Packable Rain Shell", "Outerwear", 3799, 8, "S,M,L,XL", "Taped seams, folds into its own pocket."),
    ]
    _backend.append("Products", [_clean(dict(sku=f"LW-{1001 + i}", name=n, category=c, price=p, stock=s,
                                              sizes=z, image="", description=d, active="TRUE"), "Products")
                                 for i, (n, c, p, s, z, d) in enumerate(P)])
