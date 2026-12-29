import base64
import os
from pathlib import Path
from typing import Any

import requests
import streamlit as st

API_BASE = os.getenv("NELKURAL_API_URL", "http://127.0.0.1:8000")

NODE_COLORS = {
    "Scheme": "#2E6F40",
    "Institution": "#4E3B2C",
    "Committee": "#8C5A2B",
    "Department": "#1E4D2B",
    "OfficerLevel": "#B45309",
    "Entity": "#546E7A",
}

FALLBACK_FARMER_SVG = (
    "data:image/svg+xml;utf8,"
    "%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='100' viewBox='0 0 160 100'%3E"
    "%3Crect width='160' height='62' fill='%2387CEEB'/%3E"
    "%3Ccircle cx='128' cy='22' r='12' fill='%23F59E0B'/%3E"
    "%3Crect y='62' width='160' height='38' fill='%234E9F3D'/%3E"
    "%3Cpath d='M0 72 Q40 62 80 72 T160 72 L160 100 L0 100 Z' fill='%232E6F40'/%3E"
    "%3Ccircle cx='76' cy='46' r='8' fill='%238C5A2B'/%3E"
    "%3Crect x='69' y='54' width='14' height='18' rx='3' fill='%23FFFFFF'/%3E"
    "%3Cpath d='M64 43 Q76 34 88 43 Z' fill='%23D97706'/%3E"
    "%3C/svg%3E"
)


def _resolve_farmer_image_src() -> str:
    env_path = os.getenv("NELKURAL_FARMER_IMAGE_PATH", "").strip()
    candidates = [
        Path(env_path) if env_path else None,
        Path("assets/farmer_paddy_field.jpg"),
        Path("assets/farmer_paddy_field.png"),
        Path("app/ui/assets/farmer_paddy_field.jpg"),
        Path("app/ui/assets/farmer_paddy_field.png"),
    ]
    for path in candidates:
        if path and path.exists() and path.is_file():
            ext = path.suffix.lower().lstrip(".") or "jpeg"
            mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
            encoded = base64.b64encode(path.read_bytes()).decode("ascii")
            return f"data:{mime};base64,{encoded}"
    return FALLBACK_FARMER_SVG


st.set_page_config(
    page_title="நெல்குரல் — The voice of Paddy",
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
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 1rem;
      }
      .nel-header-img {
        width: 128px;
        height: 78px;
        object-fit: cover;
        border-radius: 10px;
        border: 2px solid rgba(255, 255, 255, 0.75);
        flex-shrink: 0;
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

      /* Action buttons (e.g., Clear, Run DeepEval Check, Show neo4j graph) */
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
if "graph_cache" not in st.session_state:
    st.session_state.graph_cache = {}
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
    cached = st.session_state.source_cache.get(turn_id)
    try:
        r = requests.get(f"{API_BASE}/sources/{turn_id}", timeout=5)
        if r.ok:
            data = r.json()
            if not data.get("sources") and cached and cached.get("sources"):
                merged = {**cached, **{k: v for k, v in data.items() if v is not None}}
                merged["sources"] = cached["sources"]
                st.session_state.source_cache[turn_id] = merged
                return merged
            st.session_state.source_cache[turn_id] = data
            return data
    except Exception:
        pass
    return cached


def _format_graph_path(graph_path: Any) -> str:
    if not graph_path:
        return ""
    if isinstance(graph_path, str):
        return graph_path.strip()
    if isinstance(graph_path, list):
        return " -> ".join(str(part) for part in graph_path if part)
    return str(graph_path)


def _is_kgraph_source(src: dict[str, Any]) -> bool:
    engine = str(src.get("retrieval_engine") or src.get("engine") or "").lower()
    return engine in {"kgraph", "kg", "neo4j", "graph"} or bool(src.get("graph_path"))


def _render_source_item(
    idx: int, src: dict[str, Any], expanded: bool, is_primary: bool = False
) -> None:
    title = src.get("section_title") or src.get("title") or "Source"
    engine = src.get("retrieval_engine") or src.get("engine") or "rag"
    score = src.get("score")
    url = (src.get("url") or "").strip()
    excerpt = src.get("excerpt") or src.get("content") or ""
    graph_path = _format_graph_path(src.get("graph_path"))

    badge = " · PRIMARY" if is_primary else ""
    score_label = f" · {score}" if score is not None else ""
    with st.expander(
        f"{idx}. {title} [{engine}{score_label}{badge}]", expanded=expanded
    ):
        if url:
            st.markdown(f"**URL:** [{url}]({url})")
        if graph_path:
            st.caption("Knowledge Graph Path")
            st.code(graph_path, language="text")
        if excerpt:
            st.write(excerpt)


def _render_sources_section(sources: list[dict[str, Any]], mode_used: str) -> None:
    if not sources:
        st.info("No retrieved evidence cached for this turn.")
        return

    if mode_used == "hybrid":
        st.markdown(
            '<div class="nel-source-heading">Ranked Sources (Relevant answer First)</div>',
            unsafe_allow_html=True,
        )
        for idx, src in enumerate(sources, start=1):
            _render_source_item(idx, src, expanded=(idx == 1), is_primary=(idx == 1))
        return

    kg_sources = [s for s in sources if _is_kgraph_source(s)]
    rag_sources = [s for s in sources if not _is_kgraph_source(s)]

    if mode_used == "kgraph":
        st.markdown(
            '<div class="nel-source-heading">Knowledge Graph Sources</div>',
            unsafe_allow_html=True,
        )
        items_to_show = kg_sources or sources
        for idx, src in enumerate(items_to_show, start=1):
            _render_source_item(idx, src, expanded=(idx <= 2), is_primary=(idx == 1))
        return

    if rag_sources:
        st.markdown(
            '<div class="nel-source-heading">RAG / Web-BM25 Sources</div>',
            unsafe_allow_html=True,
        )
        for idx, src in enumerate(rag_sources, start=1):
            _render_source_item(idx, src, expanded=(idx == 1), is_primary=(idx == 1))

    if kg_sources:
        st.markdown(
            '<div class="nel-source-heading">Knowledge Graph Paths</div>',
            unsafe_allow_html=True,
        )
        for idx, src in enumerate(kg_sources, start=1):
            _render_source_item(idx, src, expanded=(idx <= 2))


def _render_neo4j_graph(graph_payload: dict[str, Any]) -> None:
    if graph_payload.get("error") and not graph_payload.get("edges"):
        st.warning(f"Neo4j query issue: {graph_payload['error']}")
        return

    nodes_raw = graph_payload.get("nodes") or []
    edges_raw = graph_payload.get("edges") or []
    if not nodes_raw and not edges_raw:
        st.info("No Neo4j nodes or relationships returned for this question.")
        return

    st.caption(
        f"Graph source: `{graph_payload.get('source', 'neo4j')}` · "
        f"Nodes: {len(nodes_raw)} · Edges: {len(edges_raw)}"
    )

    try:
        from streamlit_agraph import Config, Edge, Node, agraph

        nodes = [
            Node(
                id=str(n["id"]),
                label=str(n.get("label") or n["id"]),
                size=18,
                color=NODE_COLORS.get(str(n.get("group") or "Entity"), "#2E6F40"),
                title=f"{n.get('group', 'Entity')}: {n.get('label', n['id'])}",
            )
            for n in nodes_raw
        ]
        edges = [
            Edge(
                source=str(e["source"]),
                target=str(e["target"]),
                label=str(e.get("label") or ""),
                color="#4E3B2C",
            )
            for e in edges_raw
        ]
        config = Config(width=460, height=320, directed=True, physics=True)
        agraph(nodes=nodes, edges=edges, config=config)
    except ImportError:
        lines = ["digraph G {"]
        for e in edges_raw:
            s = str(e["source"]).replace('"', '\\"')
            t = str(e["target"]).replace('"', '\\"')
            lbl = str(e.get("label") or "").replace('"', '\\"')
            lines.append(f'  "{s}" -> "{t}" [label="{lbl}"];')
        lines.append("}")
        st.graphviz_chart("\n".join(lines))


img_bytes = Path("./farmer_img_src.png").read_bytes()
farmer_img_src = f"data:image/png;base64,{base64.b64encode(img_bytes).decode('utf-8')}"

# Header (with farmer in paddy agricultural field image)
img_path = Path("./farmer_img_src.png")
if img_path.is_file():
    encoded_img = base64.b64encode(img_path.read_bytes()).decode("utf-8")
    farmer_img_src = f"data:image/png;base64,{encoded_img}"
else:
    farmer_img_src = "https://upload.wikimedia.org/wikipedia/commons/thumb/3/3a/Rice_paddy_field_in_Tamil_Nadu.jpg/640px-Rice_paddy_field_in_Tamil_Nadu.jpg"

source_url = "https://agritech.tnau.ac.in/expert_system/paddy/Schemes.html#cs"
st.markdown(
    f"""
    <style>
      .nel-header-banner {{
        position: relative;
        background-image: linear-gradient(rgba(10, 25, 15, 0.62), rgba(10, 25, 15, 0.68)), url("{farmer_img_src}");
        background-size: cover;
        background-position: center;
        border-radius: 12px;
        padding: 24px 28px;
        color: #ffffff;
        overflow: hidden;
      }}
      .nel-header-title {{
        font-size: 1.65rem;
        font-weight: 700;
        line-height: 1.25;
        margin-bottom: 6px;
      }}
      .nel-header-sub {{
        font-size: 0.98rem;
        line-height: 1.45;
        color: #f3f7f4;
      }}
      .nel-header-source {{
        margin-top: 6px;
        font-size: 0.92rem;
        color: #e2f1e6;
      }}
      .nel-header-source a {{
        color: #a7f3d0;
        text-decoration: underline;
        font-weight: 600;
      }}
      .nel-header-source a:hover {{
        color: #ffffff;
      }}
    </style>

    <div class="nel-header nel-header-banner">
      <div>
        <div class="nel-header-title">🌾 நெல்குரல்</div>
        <div class="nel-header-sub">The voice of Paddy — Tamil Nadu Paddy Schemes Hybrid RAG Assistant</div>
        <div class="nel-header-source">
          Click here for the source link <a href="{source_url}" target="_blank" rel="noopener noreferrer">"agritech.tnau.ac.in"</a>
        </div>
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)
# Polite Kerala Disclaimer
st.markdown(
    """
    <div class="nel-disclaimer">
      <strong>Tamil Nadu Scope Notice:</strong> Only schemes and entries applicable to Tamil Nadu are included.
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

# with ctrl2:
#     scope_label = st.selectbox(
#         "Scheme Scope",
#         options=["All TN Applicable", "State Level", "Central Level"],
#         index=0,
#         key=f"scope_select_{st.session_state.reset_version}",
#     )
#     scope_map = {
#         "All TN Applicable": "all",
#         "State Level": "state",
#         "Central Level": "central",
#     }
#     selected_scope = scope_map[scope_label]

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
    "நெல்குரல் AI தரும் பதில்கள்",
    expanded=len(st.session_state.messages) == 0,
):
    st.markdown("""
- **விவசாயத் திட்டங்கள்:** விதைத் தேர்வு, பயிற்சி, அரசு மானியங்கள் மற்றும் பயிர் வழிகாட்டுதல்
- **பண்ணை இயந்திரமயமாக்கல் திட்டங்கள்** டிராக்டர், அறுவடை இயந்திரங்கள் மற்றும் உபகரண மானியங்கள்
- **கடன் திட்டங்கள்:** பயிர்க்கடன், வட்டி மானியம் மற்றும் எளிய நிதி உதவி விவரங்கள்
- **தகுதிகள் மற்றும் தொடர்புகள்:** திட்டத் தகுதிகள் மற்றும் அணுக வேண்டிய அதிகாரிகள், அலுவலக விவரங்கள்
        """)

# Multilingual Search label
st.markdown("**Ask in English · தமிழ் · Tanglish**")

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
                winner = msg.get("winning_engine")
                win_html = (
                    f' &nbsp;&nbsp; Winner: <span class="nel-meta-pill">{winner}</span>'
                    if winner and winner != "none"
                    else ""
                )
                st.markdown(
                    f'Mode: <span class="nel-meta-pill">{msg.get("mode_used", "hybrid")}</span> '
                    f'&nbsp;&nbsp; Trace: <span class="nel-meta-pill">{tid}</span>{win_html}{fb}',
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
            st.session_state.graph_cache = {}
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
                    "scope": "all",
                    "officer_level": "all",
                    "top_k": top_k,
                },
                timeout=45,
            )
            resp.raise_for_status()
            data = resp.json()
            turn_id = data["turn_id"]
            action_props = data.get("action_properties", {})
            st.session_state.source_cache[turn_id] = {
                "turn_id": turn_id,
                "mode_used": data["mode_used"],
                "fallback_used": data["fallback_used"],
                "sources": data.get("sources", []),
                "action_properties": action_props,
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
                    "winning_engine": action_props.get("winning_engine"),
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
        mode_used = payload.get("mode_used", selected_mode)
        winner_engine = props.get("winning_engine", "—")
        top_score = props.get("top_score")
        top_score_label = f"{top_score}" if top_score is not None else "—"
        st.markdown(
            f"""
            <div class="nel-card">
              <strong>Tracing:</strong> <span class="nel-meta-pill">{props.get("tracing_enabled", True)}</span><br/>
              <strong>Turn:</strong> <span class="nel-meta-pill">{active_tid}</span><br/>
              <strong>Mode:</strong> <span class="nel-meta-pill">{mode_used}</span><br/>
              <strong>Winner:</strong> <span class="nel-meta-pill">{winner_engine}</span> (score: {top_score_label})<br/>
              <strong>Guardrail:</strong> <span class="nel-meta-pill">{props.get("guardrails_status", "pass")}</span><br/>
              <strong>Web-BM25 Fallback:</strong> <span class="nel-meta-pill">{payload.get("fallback_used", False)}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        sources = payload.get("sources", [])
        _render_sources_section(sources, mode_used=mode_used)

        btn_eval, btn_graph = st.columns(2)
        with btn_eval:
            eval_clicked = st.button("Run DeepEval Check", key=f"eval_{active_tid}")
        with btn_graph:
            if st.button("Show neo4j graph", key=f"graph_{active_tid}"):
                try:
                    gr = requests.get(f"{API_BASE}/graph/{active_tid}", timeout=15)
                    gr.raise_for_status()
                    st.session_state.graph_cache[active_tid] = gr.json()
                except Exception as exc:
                    st.session_state.graph_cache[active_tid] = {
                        "error": str(exc),
                        "nodes": [],
                        "edges": [],
                    }

        if eval_clicked:
            try:
                ev = requests.post(
                    f"{API_BASE}/eval",
                    json={
                        "query": payload.get("query", ""),
                        "answer": payload.get("answer", ""),
                        "retrieval_context": [
                            s.get("excerpt") or _format_graph_path(s.get("graph_path"))
                            for s in sources
                        ],
                    },
                    timeout=60,
                ).json()
                st.json(ev.get("scores", ev))
            except Exception as exc:
                st.warning(f"Eval failed: {exc}")

        if active_tid in st.session_state.graph_cache:
            st.markdown(
                '<div class="nel-source-heading">Neo4j Graph</div>',
                unsafe_allow_html=True,
            )
            _render_neo4j_graph(st.session_state.graph_cache[active_tid])
    else:
        st.markdown(
            '<div class="nel-source-heading">Source</div>', unsafe_allow_html=True
        )
        st.info("Ask a question to inspect retrieved sources for the latest turn.")
