"""The demo screen.

    uv run --env-file .env streamlit run ui/streamlit_app.py

The API must be running. Text that came from documents or people is shown with
`st.text` and data tables, which do not treat it as formatting.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st

from ui import api

COLOURS = {"approve": st.success, "reject": st.error, "review": st.warning}


def main() -> None:
    st.set_page_config(page_title="ClaimGraph", layout="wide")
    st.title("ClaimGraph")
    st.caption("Advice on motor insurance claims. Synthetic data only. A person decides.")

    with st.sidebar:
        url = st.text_input("API address", os.getenv("API_URL", "http://127.0.0.1:8000"))
        token = st.text_input(
            "API token", os.getenv("API_BEARER_TOKEN", ""), type="password"
        )
    client = api.ApiClient(url, token)

    claim_id = st.text_input("Claim number", placeholder="CLM-2001").strip()
    if st.button("Assess this claim", type="primary", disabled=not claim_id):
        try:
            run_id = client.start_run(claim_id)
            st.session_state["run_id"] = run_id
            with st.spinner("Reading the documents, the policy and the links..."):
                client.wait_for(run_id)
        except api.ApiError as error:
            st.error(str(error))

    run_id = st.session_state.get("run_id")
    if not run_id:
        return
    try:
        show(client, client.get_run(run_id))
    except api.ApiError as error:
        st.error(str(error))


def show(client: api.ApiClient, run: dict) -> None:
    st.subheader("Result")
    st.text(f"Claim {run['claim_id']} - run {run['run_id']} - {run['status']}")
    recommendation = run["recommendation"]
    if run["status"] == "running":
        st.info("Still running. If the API was restarted meanwhile, assess the claim again.")
        st.button("Check again")
    elif recommendation is None:
        st.error("This run gave no answer.")
    else:
        COLOURS[recommendation](f"Recommendation: {recommendation.upper()}")
        left, middle, right = st.columns(3)
        payable = run["payable"]
        left.metric("Payable (INR)", "-" if payable is None else f"{payable:,.0f}")
        middle.metric("Coverage", run["coverage"] or "-")
        right.metric("Fraud flags", len(run["flags"]))
        st.markdown("**Reasons**")
        for reason in run["reasons"]:
            st.text(reason)
        if run["citations"]:
            st.markdown("**Pages to check**")
            st.dataframe(run["citations"], hide_index=True)

    if run["review"]:
        st.subheader("Reviewer's decision")
        st.text(f"{run['review']['outcome'].upper()} by {run['review']['reviewer']}")
        if run["review"]["note"]:
            st.text(run["review"]["note"])
    elif run["status"] == "awaiting_review":
        review_form(client, run["run_id"])

    with st.expander("How it got there"):
        st.dataframe(client.trace(run["run_id"]), hide_index=True)
    with st.expander("What this claim is linked to"):
        try:
            graph = client.graph(run["claim_id"])
            st.graphviz_chart(api.dot(graph, run["claim_id"]))
        except api.ApiError as error:
            st.info(str(error))


def review_form(client: api.ApiClient, run_id: str) -> None:
    st.subheader("Your decision")
    with st.form("review"):
        outcome = st.radio("Outcome", ["approve", "reject"], index=None, horizontal=True)
        reviewer = st.text_input("Your name")
        note = st.text_area("Note (optional)")
        if st.form_submit_button("Record decision"):
            if not outcome or not reviewer.strip():
                st.error("Choose an outcome and give your name.")
                return
            client.review(run_id, outcome, reviewer, note)
            st.rerun()


main()
