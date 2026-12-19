"""Central config: reads Streamlit secrets first, then environment / .env."""
import os
from dotenv import load_dotenv

load_dotenv(".env1")


def get(key: str, default: str = "") -> str:
    try:
        import streamlit as st
        if key in st.secrets:
            return str(st.secrets[key])
    except Exception:
        pass
    return os.getenv(key, default)


# The Agents SDK reads the key from the environment.
if get("OPENAI_API_KEY"):
    os.environ["OPENAI_API_KEY"] = get("OPENAI_API_KEY")

MODEL = get("OPENAI_MODEL", "gpt-4o-mini")
BRAND = "Loomwell"
