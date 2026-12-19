import streamlit as st

st.set_page_config(page_title="Loomwell", page_icon="🧵", layout="wide")
pg = st.navigation([st.Page("storefront.py", title="Storefront", icon="🛍️", default=True),
                    st.Page("admin.py", title="Admin console", icon="🛠️")])
pg.run()
