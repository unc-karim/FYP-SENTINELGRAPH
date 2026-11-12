"""Replay-order provenance graph of recorded evidence (P3-0 feasibility spike)."""

import sys
from pathlib import Path

# streamlit run executes a file; make repository imports independent of its cwd.
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import streamlit as st
import streamlit.components.v1 as components

from provenance.explorer import SHOPPING_DEMO, demo_html

st.set_page_config(page_title="Provenance graph", layout="wide")
st.title("Provenance graph")
st.caption("Offline observation-prefix replay of recorded evidence, in log order. "
           "This is not monitor-visible history: the logs carry no monitor receipt times. "
           f"Source: `{SHOPPING_DEMO['source']}`")
components.html(st.cache_data(demo_html)(), height=920)
