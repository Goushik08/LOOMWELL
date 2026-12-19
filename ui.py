import base64, html
import streamlit as st

CSS = """<style>
@import url('https://fonts.googleapis.com/css2?family=Sora:wght@500;600;700&family=DM+Sans:wght@400;500;600&display=swap');
html, body, [class*="css"], .stMarkdown { font-family:'DM Sans',sans-serif; }
h1,h2,h3,h4 { font-family:'Sora',sans-serif !important; letter-spacing:-.02em; color:#0F172A; }
.block-container { padding-top:1.4rem; max-width:1240px; }
.hero { background:#0F172A; color:#fff; border-radius:20px; padding:2.6rem 2.8rem; margin-bottom:1.4rem;
        background-image:linear-gradient(135deg,#0F172A 55%,#1d2f8f 130%); }
.hero h1 { color:#fff; font-size:2.7rem; line-height:1.08; margin:0 0 .6rem; max-width:640px; }
.hero p { color:#c7d0ea; margin:0; font-size:1.05rem; max-width:560px; }
.hero .perks { margin-top:1.1rem; color:#fff; font-weight:500; font-size:.92rem; }
.pcard { background:#fff; border:1px solid #E3E5EB; border-radius:14px; overflow:hidden; }
.pcard img { width:100%; height:240px; object-fit:cover; display:block; }
.pbody { padding:.85rem 1rem .5rem; }
.pname { font-weight:600; font-size:1rem; color:#0F172A; }
.pcat { font-size:.8rem; color:#64748b; }
.price { font-family:'Sora',sans-serif; font-weight:600; color:#0F172A; margin-top:.2rem; }
.pdesc { font-size:.84rem; color:#475569; margin:.3rem 0 .2rem; min-height:2.4em; }
.badge { display:inline-block; padding:2px 11px; border-radius:999px; font-size:.78rem; font-weight:600; }
.g { background:#DCFCE7; color:#166534 } .r { background:#FEE2E2; color:#991B1B }
.a { background:#FEF3C7; color:#92400E } .b { background:#DBEAFE; color:#1E40AF } .n { background:#E5E7EB; color:#374151 }
.panel { background:#fff; border:1px solid #E3E5EB; border-radius:14px; padding:1rem 1.2rem; margin-bottom:.8rem; }
.kpi { background:#fff; border:1px solid #E3E5EB; border-radius:14px; padding:1rem 1.2rem; }
.kpi .v { font-family:'Sora',sans-serif; font-size:1.7rem; font-weight:700; color:#0F172A; }
.kpi .l { color:#64748b; font-size:.85rem; }
.stButton>button, .stFormSubmitButton>button { border-radius:10px; font-weight:600; }
.stTabs [data-baseweb="tab"] { font-weight:600; }
</style>"""

COLORS = {"T-Shirts": "#C9D6FF", "Shirts": "#CDE8DC", "Bottoms": "#E2D8C8", "Outerwear": "#BFC7D9", "Knitwear": "#F0D5D5"}
BADGE = {"Confirmed": "b", "Placed": "n", "Shipped": "b", "Out for Delivery": "b", "Delivered": "g", "Cancelled": "r", "Payment Failed": "r",
         "Paid": "g", "Pending": "a", "COD Pending": "a", "Failed": "r", "Refunded": "n", "Resolved": "g", "Awaiting Human Approval": "a",
         "Escalated": "r", "Approved": "g", "Rejected": "r", "Label Created": "n", "In Transit": "b"}


def inject():
    st.markdown(CSS, unsafe_allow_html=True)


def badge(text):
    return f'<span class="badge {BADGE.get(text, "n")}">{html.escape(str(text))}</span>'


def placeholder(name, category):
    bg = COLORS.get(category, "#DDE1EA")
    words = "".join(f"<tspan x='50%' dy='1.25em'>{html.escape(w)}</tspan>" for w in name.split()[:3])
    svg = (f"<svg xmlns='http://www.w3.org/2000/svg' width='600' height='640'><rect width='100%' height='100%' fill='{bg}'/>"
           f"<text x='50%' y='40%' text-anchor='middle' font-family='Arial' font-size='34' font-weight='700' fill='#0F172A' opacity='.75'>{words}</text></svg>")
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def kpi(col, value, label):
    col.markdown(f'<div class="kpi"><div class="v">{value}</div><div class="l">{label}</div></div>', unsafe_allow_html=True)
