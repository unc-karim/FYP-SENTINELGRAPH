"""Replay-order provenance graph of recorded evidence for any execution in the shared source catalog."""

import sys
from pathlib import Path

# streamlit run executes a file; make repository imports independent of its cwd.
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import streamlit as st
import streamlit.components.v1 as components

from provenance import forecast_replay
from provenance.explorer import SHOPPING_DEMO, bundle_for, catalog, demo_html, render_html, source_locator


@st.cache_data
def source_html(source_id: str) -> str:
    return render_html(bundle_for(catalog()[source_id]))


@st.cache_data
def forecast_html(run_id: str, model: str) -> str:
    return render_html(forecast_replay.bundle(run_id, model))


st.set_page_config(page_title="Provenance graph", layout="wide")
st.title("Provenance graph")
sealed = forecast_replay.runs_with_logs()
group = st.radio("Executions", ["Recorded executions", "Sealed live runs with saved forecasts"], horizontal=True,
                 key="provenance_group") if sealed else "Recorded executions"
if group != "Recorded executions":
    models = forecast_replay.replay()["models"]
    left, right = st.columns([3, 2])
    titles = dict(sealed)
    run_id = left.selectbox("Sealed test run (live Qwen3-8B session)", list(titles), format_func=titles.get, key="forecast_run")
    model = right.selectbox("Forecaster", list(models), format_func=lambda m: models[m]["label"], key="forecast_model")
    st.caption("Offline observation-prefix replay of a recorded live session. The panel shows the forecaster's saved "
               "scores at the last completed action of each frame; the verifier column is an evaluation overlay. "
               f"Scores: `{models[model]['source']}` · log: `sealed-test/{run_id}`")
    components.html(forecast_html(run_id, model), height=920)
    st.stop()
caption = st.empty()  # filled after the selection, shown above it
sources = catalog()
ids = list(sources)
demo = [i for i in ids if Path(sources[i]['path']).resolve() == SHOPPING_DEMO['path'].resolve()]
source_id = st.selectbox("Execution source", ids, index=ids.index(demo[0]) if demo else 0, key="provenance_source",
                         format_func=lambda i: f"{sources[i]['kind']} · {sources[i]['name']}")
is_demo = source_id in demo
caption.caption("Offline observation-prefix replay of recorded evidence, in log order. "
                "This is not monitor-visible history: the logs carry no monitor receipt times. "
                f"Source: `{SHOPPING_DEMO['source'] if is_demo else source_locator(sources[source_id])}`")
components.html(st.cache_data(demo_html)() if is_demo else source_html(source_id), height=920)
