import os
from typing import Any

import requests
import streamlit as st

API_BASE = os.getenv("NELKURAL_API_URL", "http://127.0.0.1:8000")

st.set_page_config(
    page_title="NelKural — The voice of Paddy",
    page_icon="🌾",
    layout="wide",
)

st.markdown(
    """
    <style>
      .stApp, [data-testid="stAppViewContainer"] {
        background-color: #FAF9F5 !important;
        color: #1F1812 !important;
      }
      [data-testid="stHeader"] {
        background-color: #FAF9F5 !important;
      }
      .nel-header {
        background: linear-gradient(120deg, #2E6F40 0%, #4E3B2C 100%);
        color: #FFFFFF !important;
        padding: 1.1rem 1.4rem;
        border-radius: 14px;
        margin-bottom: 0.75rem;
      }
      .nel-caption {
        color: #EAF5EC !important;
        font-size: 0.95rem;
        margin-top: 0.15rem;
      }
      .nel-disclaimer {
        background-color: #F4EFE6;
        border-left: 4px solid #8C5A2B;
        padding: 0.65rem 0.9rem;
        border-radius: 8px;
        font-size: 0.9rem;
        color: #261E17 !important;
        margin-bottom: 0.75rem;
      }
      .nel-card {
        background-color: #FFFFFF;
        border: 1px solid #CFC6B8;
        border-radius: 12px;
        padding: 0.85rem 1rem;
        margin-bottom: 0.65rem;
        color: #1F1812 !important;
      }
      .nel-source-heading {
        font-size: 1.1rem;
        font-weight: 700;
        color: #2E6F40 !important;
        margin: 0.35rem 0 0.5rem 0;
        padding-bottom: 0.25rem;
        border-bottom: 2px solid #D9D2C5;
      }

      /* Retrieval Engine horizontal radio circles & labels (paddy green) */
      [data-testid="stRadio"] label[data-baseweb="radio"] > div:first-child {
        background-color: #E7F3E9 !important;
        border-color: #2E6F40 !important;
      }
      [data-testid="stRadio"] input[type="radio"]:checked + div,
      [data-testid="stRadio"] label[data-baseweb="radio"]:has(input:checked) > div:first-child {
        background-color: #2E6F40 !important;
        border-color: #2E6F40 !important;
      }
      [data-testid="stRadio"] label[data-baseweb="radio"] > div:first-child > div {
        background-color: #FFFFFF !important;
      }
      [data-testid="stRadio"] label[data-baseweb="radio"]:hover > div:first-child {
        border-color: #163B20 !important;
        box-shadow: 0 0 0 3px rgba(46, 111, 64, 0.18) !important;
      }
      [data-testid="stRadio"] label[data-baseweb="radio"] span,
      [data-testid="stRadio"] label[data-baseweb="radio"] p {
        color: #1F1812 !important;
      }
      [data-testid="stRadio"] label[data-baseweb="radio"]:has(input:checked) span,
      [data-testid="stRadio"] label[data-baseweb="radio"]:has(input:checked) p {
        color: #163B20 !important;
        font-weight: 700 !important;
      }

      /* Scheme Scope (st.selectbox) - paddy green box + green popover options */
      [data-testid="stSelectbox"] [data-baseweb="select"] > div {
        background-color: #E7F3E9 !important;
        border: 1px solid #2E6F40 !important;
        border-radius: 10px !important;
        color: #163B20 !important;
      }
      [data-testid="stSelectbox"] [data-baseweb="select"] span,
      [data-testid="stSelectbox"] [data-baseweb="select"] svg {
        color: #163B20 !important;
        fill: #163B20 !important;
      }
      [data-testid="stSelectbox"] [data-baseweb="select"] > div:hover {
        background-color: #CBE5D1 !important;
        border-color: #1E4D2B !important;
      }
      [data-testid="stSelectbox"] [data-baseweb="popover"] [role="option"],
      [data-testid="stSelectbox"] [data-baseweb="popover"] [role="option"] {
        background-color: #F4F9F5 !important;
        color: #163B20 !important;
      }
      [data-testid="stSelectbox"] [data-baseweb="popover"] [role="option"]:hover,
      [data-testid="stSelectbox"] [data-baseweb="popover"] [aria-selected="true"] {
        background-color: #2E6F40 !important;
        color: #FFFFFF !important;
      }

      /* Slider accent */
      [data-testid="stSlider"] [data-testid="stThumbValue"],
      [data-testid="stSlider"] label {
        color: #163B20 !important;
      }

      /* Action buttons (e.g., Clear, Run DeepEval Check) */
      div.stButton > button {
        background-color: #2E6F40 !important;
        color: #FFFFFF !important;
        border: 1px solid #235631 !important;
        font-weight: 600 !important;
      }
      div.stButton > button:hover {
        background-color: #4E3B2C !important;
        border-color: #4E3B2C !important;
        color: #FFFFFF !important;
      }

      /* Chat messages & captions */
      [data-testid="stChatMessage"] {
        background-color: #FFFFFF !important;
        border: 1px solid #D9D2C5 !important;
        border-radius: 12px !important;
        padding: 0.5rem 0.75rem !important;
      }
      [data-testid="stChatMessage"] p,
      [data-testid="stChatMessage"] li,
      [data-testid="stChatMessage"] span,
      [data-testid="stCaptionContainer"],
      .stMarkdown, .stMarkdown p, .stMarkdown li, label {
        color: #1F1812 !important;
      }

      /* Mode & Trace inline pills */
      .nel-meta-pill {
        display: inline-block;
        background-color: #E7F3E9 !important;
        color: #163B20 !important;
        border: 1px solid #9EC4A8;
        border-radius: 6px;
        padding: 0.1rem 0.45rem;
        font-family: monospace;
        font-size: 0.82rem;
        font-weight: 600;
      }

      /* Bottom chat input container & textarea */
      [data-testid="stChatInput"],
      [data-testid="stChatInput"] > div,
      [data-testid="stChatInput"] textarea {
        background-color: #FFFFFF !important;
        color: #1F1812 !important;
        border-color: #2E6F40 !important;
        caret-color: #2E6F40 !important;
      }
      [data-testid="stChatInput"] textarea::placeholder {
        color: #6B5E52 !important;
      }

      /* Inspector expander header & body */
      [data-testid="stExpander"] summary {
        background-color: #EAE4D7 !important;
        color: #1F1812 !important;
        border-radius: 8px !important;
      }
      [data-testid="stExpander"] summary span,
      [data-testid="stExpanderDetails"] {
        color: #1F1812 !important;
      }
    </style>
    """,
    unsafe_allow_html=True,
)

if "messages" not in st.session_state:
    st.session_state.messages = []
if "active_turn_id" not in st.session_state:
    st.session_state.active_turn_id = None
if "source_cache" not in st.session_state:
    st.session_state.source_cache = {}
if "reset_version" not in st.session_state:
    st.session_state.reset_version = 0


def fetch_health() -> dict[str, Any] | None:
    try:
        r = requests.get(f"{API_BASE}/health", timeout=4)
        if r.ok:
            return r.json()
    except Exception:
        return None
    return None


def fetch_sources(turn_id: str) -> dict[str, Any] | None:
    try:
        r = requests.get(f"{API_BASE}/sources/{turn_id}", timeout=5)
        if r.ok:
            data = r.json()
            st.session_state.source_cache[turn_id] = data
            return data
    except Exception:
        pass
    return st.session_state.source_cache.get(turn_id)


# Header
st.markdown(
    """
    <div class="nel-header">
      <div style="font-size:1.65rem;font-weight:700;">🌾 NelKural</div>
      <div class="nel-caption">The voice of Paddy — Tamil Nadu Paddy Schemes Hybrid RAG Assistant</div>
    </div>
    """,
    unsafe_allow_html=True,
)

# Polite Kerala Disclaimer
st.markdown(
    """
    <div class="nel-disclaimer">
      <strong>Tamil Nadu Scope Notice:</strong> Kerala-specific entries (such as <em>Crop Insurance Scheme: Kerala</em>)
      are excluded because NelKural serves Tamil Nadu paddy farmers.
    </div>
    """,
    unsafe_allow_html=True,
)

# Always-visible RAG Mode Toggle, Scope Selector, Top-K Slider & Health Strip
ctrl1, ctrl2, ctrl3, ctrl4 = st.columns([2.3, 1.3, 1.0, 1.4])
with ctrl1:
    mode_label = st.radio(
        "Retrieval Engine",
        options=["Traditional RAG", "K-Graph", "Hybrid (Both)"],
        index=2,
        horizontal=True,
        key=f"rag_mode_toggle_{st.session_state.reset_version}",
    )
    mode_map = {
        "Traditional RAG": "traditional",
        "K-Graph": "kgraph",
        "Hybrid (Both)": "hybrid",
    }
    selected_mode = mode_map[mode_label]

with ctrl2:
    scope_label = st.selectbox(
        "Scheme Scope",
        options=["All TN Applicable", "State Level", "Central Level"],
        index=0,
        key=f"scope_select_{st.session_state.reset_version}",
    )
    scope_map = {
        "All TN Applicable": "all",
        "State Level": "state",
        "Central Level": "central",
    }
    selected_scope = scope_map[scope_label]

with ctrl3:
    top_k = st.slider(
        "Top-K",
        min_value=1,
        max_value=10,
        value=4,
        step=1,
        help="Number of top retrieved chunks / graph records to pass to the LLM",
        key=f"top_k_slider_{st.session_state.reset_version}",
    )

with ctrl4:
    health = fetch_health()
    if health:
        o_ok = health["openai"]["status"] == "ready"
        f_ok = health["faiss"]["status"] == "ready"
        n_ok = health["neo4j"]["status"] == "ready"
        st.caption("Live Status")
        st.markdown(
            f"{'🟢' if o_ok else '🔴'} OpenAI · "
            f"{'🟢' if f_ok else '🟡'} FAISS · "
            f"{'🟢' if n_ok else '🟡'} Neo4j"
        )
    else:
        st.caption("Live Status")
        st.markdown("🔴 API Offline")

# Capability Welcome Card
with st.expander(
    "Capability Overview — What NelKural Answers",
    expanded=len(st.session_state.messages) == 0,
):
    st.markdown("""
        * **Quality Seed Programs:**
        * **Productivity & Crop Demonstrations:** 
        * **Inputs, Infrastructure & Credit/Insurance:** 
        * **Full Scheme Details & Contacts:** 
        """)

# Multilingual Search label
st.markdown("**Multilingual Search: English · தமிழ் · Tanglish**")

# Main Chat + Source Inspector Layout
chat_col, inspector_col = st.columns([1.75, 1.0])

with chat_col:
    for msg in st.session_state.messages:
        role = msg["role"]
        avatar = "🧑‍🌾" if role == "user" else "🤖"
        with st.chat_message(role, avatar=avatar):
            st.markdown(msg["content"])
            if role == "assistant" and msg.get("turn_id"):
                tid = msg["turn_id"]
                fb = " · Web-BM25 Fallback" if msg.get("fallback_used") else ""
                st.markdown(
                    f'Mode: <span class="nel-meta-pill">{msg.get("mode_used", "hybrid")}</span> '
                    f'&nbsp;&nbsp; Trace: <span class="nel-meta-pill">{tid}</span>{fb}',
                    unsafe_allow_html=True,
                )

    prompt_to_send = st.chat_input(
        "Ask NelKural in English, தமிழ், or Tanglish...",
        key=f"chat_input_{st.session_state.reset_version}",
    )

    _, clear_col = st.columns([5.0, 1.0])
    with clear_col:
        if st.button("Clear", key="clear_chat_btn", width="stretch"):
            st.session_state.messages = []
            st.session_state.active_turn_id = None
            st.session_state.source_cache = {}
            st.session_state.reset_version += 1
            st.rerun()

    if prompt_to_send:
        st.session_state.messages.append({"role": "user", "content": prompt_to_send})
        with st.chat_message("user", avatar="🧑‍🌾"):
            st.markdown(prompt_to_send)

        try:
            resp = requests.post(
                f"{API_BASE}/chat",
                json={
                    "query": prompt_to_send,
                    "mode": selected_mode,
                    "scope": selected_scope,
                    "officer_level": "all",
                    "top_k": top_k,
                },
                timeout=45,
            )
            resp.raise_for_status()
            data = resp.json()
            turn_id = data["turn_id"]
            st.session_state.source_cache[turn_id] = {
                "turn_id": turn_id,
                "mode_used": data["mode_used"],
                "fallback_used": data["fallback_used"],
                "sources": data.get("sources", []),
                "action_properties": data.get("action_properties", {}),
                "query": prompt_to_send,
                "answer": data["answer"],
            }
            assistant_text = data["answer"]
            if data.get("guardrail_notice"):
                assistant_text = f"{assistant_text}\n\n> {data['guardrail_notice']}"

            st.session_state.messages.append(
                {
                    "role": "assistant",
                    "content": assistant_text,
                    "turn_id": turn_id,
                    "mode_used": data["mode_used"],
                    "fallback_used": data["fallback_used"],
                }
            )
            st.session_state.active_turn_id = turn_id
            st.rerun()
        except Exception as exc:
            err_msg = f"Backend call failed: {exc}"
            st.session_state.messages.append({"role": "assistant", "content": err_msg})
            st.rerun()

with inspector_col:
    st.markdown("### Retrieval & Guardrail Inspector")

    active_tid = st.session_state.active_turn_id
    if active_tid:
        payload = fetch_sources(active_tid) or {}
        props = payload.get("action_properties", {})
        st.markdown(
            f"""
            <div class="nel-card">
              <strong>Turn:</strong> <span class="nel-meta-pill">{active_tid}</span><br/>
              <strong>Mode:</strong> <span class="nel-meta-pill">{payload.get("mode_used", "hybrid")}</span><br/>
              <strong>Guardrail:</strong> <span class="nel-meta-pill">{props.get("guardrails_status", "pass")}</span><br/>
              <strong>Tracing:</strong> <span class="nel-meta-pill">{props.get("tracing_enabled", True)}</span><br/>
              <strong>Web-BM25 Fallback:</strong> <span class="nel-meta-pill">{payload.get("fallback_used", False)}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown(
            '<div class="nel-source-heading">Source</div>', unsafe_allow_html=True
        )

        sources = payload.get("sources", [])
        if not sources:
            st.info("No retrieved evidence cached for this turn.")
        for idx, src in enumerate(sources, start=1):
            with st.expander(
                f"{idx}. {src.get('section_title', 'Source')} [{src.get('retrieval_engine')}]",
                expanded=(idx == 1),
            ):
                st.write(f"**URL:** {src.get('url')}")
                if src.get("score") is not None:
                    st.write(f"**Score:** {src.get('score')}")
                if src.get("graph_path"):
                    st.code(src.get("graph_path"), language="text")
                st.write(src.get("excerpt", ""))

        if st.button("Run DeepEval Check", key=f"eval_{active_tid}"):
            try:
                ev = requests.post(
                    f"{API_BASE}/eval",
                    json={
                        "query": payload.get("query", ""),
                        "answer": payload.get("answer", ""),
                        "retrieval_context": [s.get("excerpt", "") for s in sources],
                    },
                    timeout=60,
                ).json()
                st.json(ev.get("scores", ev))
            except Exception as exc:
                st.warning(f"Eval failed: {exc}")
    else:
        st.markdown(
            '<div class="nel-source-heading">Source</div>', unsafe_allow_html=True
        )
        st.info("Ask a question to inspect retrieved sources for the latest turn.")
