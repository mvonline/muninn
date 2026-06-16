import sys
sys.path.insert(0, "/app")

import os
import re
import streamlit as st
from retrieval.retriever import retrieve
from storage.vector_store import wait_for_qdrant
from jira_client import fetch_ticket
import ollama

OLLAMA_HOST = os.getenv("OLLAMA_URL", "http://ollama:11434")
DEFAULT_MODEL = os.getenv("LLM_MODEL", "gemma4")

TICKET_RE = re.compile(r"\b([A-Z][A-Z0-9]+-\d+)\b")

# ---------------------------------------------------------------------------
# Page config
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="Muninn",
    page_icon="🪶",
    layout="wide",
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
@st.cache_resource
def init():
    wait_for_qdrant()


def _source_badge(source: str) -> str:
    colors = {
        "confluence": "#0052CC",
        "pdf":        "#D32F2F",
        "docx":       "#1565C0",
        "web":        "#2E7D32",
        "github":     "#24292F",
    }
    color = colors.get(source, "#555")
    return (
        f'<span style="background:{color};color:white;padding:2px 6px;'
        f'border-radius:4px;font-size:0.7em;font-weight:600;">'
        f'{source.upper()}</span>'
    )


def _build_context(results: list[dict]) -> str:
    parts = []
    for i, r in enumerate(results, 1):
        title = r.get("title") or r.get("file") or "Document"
        source = r.get("source", "unknown")
        text = r.get("text", "").strip()
        parts.append(f"[Source {i} — {title} ({source})]\n{text}")
    return "\n\n---\n\n".join(parts)


def _stream_answer(
    question: str,
    context: str,
    model: str,
    tickets: list[dict],
):
    if tickets:
        ticket_block = "\n".join(
            f"Jira {t['id']} ({t['type']} | {t['status']}): {t['summary']}\n{t['description']}"
            for t in tickets
        )
        system = (
            "You are a senior software engineer helping a developer implement a Jira ticket. "
            "You have the ticket details and relevant code and documentation below. "
            "Give a concrete, step-by-step implementation plan with code examples where helpful. "
            "Cite relevant sources inline as [Source N].\n\n"
            f"Ticket details:\n{ticket_block}"
        )
    else:
        system = (
            "You are a helpful assistant. Answer the question using only the provided sources. "
            "Cite relevant source numbers inline as [Source N]. "
            "If the sources don't contain enough information, say so clearly."
        )

    prompt = f"{system}\n\nSources:\n{context}\n\nQuestion: {question}"

    client = ollama.Client(host=OLLAMA_HOST)
    for chunk in client.chat(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        stream=True,
    ):
        yield chunk.message.content


def _render_sources(results: list[dict]) -> None:
    for i, r in enumerate(results, 1):
        title = r.get("title") or r.get("file") or "Untitled"
        source = r.get("source", "")
        score = r.get("score", 0)
        badge = _source_badge(source)

        location_parts = []
        if r.get("breadcrumb"):
            location_parts.append(r["breadcrumb"])
        elif r.get("file"):
            loc = r["file"]
            if r.get("page"):
                loc += f" · p.{r['page']}"
            location_parts.append(loc)
        if r.get("url"):
            location_parts.append(f'<a href="{r["url"]}" target="_blank">↗</a>')

        location = "  ·  ".join(location_parts) if location_parts else ""
        snippet = r.get("text", "")[:200].replace("\n", " ").strip()
        if len(r.get("text", "")) > 200:
            snippet += "…"

        st.markdown(
            f"**{i}. {title}** {badge} "
            f'<span style="color:#888;font-size:0.8em;">score {score:.3f}</span>  '
            f'<span style="color:#666;font-size:0.8em;">{location}</span>\n\n'
            f'<span style="color:#555;font-size:0.85em;">{snippet}</span>',
            unsafe_allow_html=True,
        )


def _render_ticket(ticket: dict) -> None:
    st.markdown(
        f"**[{ticket['id']}]({ticket['url']})** — {ticket['summary']}  \n"
        f'<span style="color:#888;font-size:0.85em;">'
        f"{ticket['type']}  ·  {ticket['status']}  ·  {ticket['priority']}"
        f"</span>",
        unsafe_allow_html=True,
    )
    if ticket["description"]:
        st.markdown(
            f'<div style="color:#444;font-size:0.85em;margin-top:4px;">'
            f'{ticket["description"][:600]}{"…" if len(ticket["description"]) > 600 else ""}'
            f"</div>",
            unsafe_allow_html=True,
        )


# ---------------------------------------------------------------------------
# Boot
# ---------------------------------------------------------------------------
init()

# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### 🪶 Muninn")
    st.caption("Memory raven")
    st.divider()

    k = st.slider("Chunks to retrieve", min_value=1, max_value=20, value=5)

    source_label = st.selectbox(
        "Filter by source",
        ["All", "Confluence", "PDF", "DOCX", "Web", "GitHub"],
    )
    source_filter = None if source_label == "All" else source_label.lower()

    st.divider()
    model_name = st.text_input("Ollama model", value=DEFAULT_MODEL)

    st.divider()
    if st.button("Clear chat", use_container_width=True):
        st.session_state.messages = []
        st.rerun()

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
st.title("🪶 Muninn")
st.caption(
    "Ask anything — or mention a Jira ticket (e.g. **PROJ-123**) to get an "
    "implementation plan grounded in your codebase and docs."
)

if "messages" not in st.session_state:
    st.session_state.messages = []

for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if msg.get("tickets"):
            with st.expander(f"Jira tickets ({len(msg['tickets'])})"):
                for t in msg["tickets"]:
                    _render_ticket(t)
        if msg.get("sources"):
            with st.expander(f"Sources ({len(msg['sources'])})"):
                _render_sources(msg["sources"])

if query := st.chat_input("Ask Muninn anything, or drop a Jira ticket ID…"):
    st.session_state.messages.append({"role": "user", "content": query})
    with st.chat_message("user"):
        st.markdown(query)

    with st.chat_message("assistant"):
        # --- Jira ticket detection ---
        ticket_ids = TICKET_RE.findall(query)
        tickets: list[dict] = []
        if ticket_ids:
            with st.spinner(f"Fetching {', '.join(ticket_ids)} from Jira…"):
                for tid in ticket_ids:
                    t = fetch_ticket(tid)
                    if t:
                        tickets.append(t)
            if not tickets:
                st.warning(
                    "Ticket IDs detected but Jira returned nothing. "
                    "Check JIRA_URL and credentials in .env.",
                    icon="⚠️",
                )

        # --- Qdrant retrieval ---
        # Enrich query with ticket text so the vector search is ticket-aware
        search_query = query
        if tickets:
            extra = " ".join(
                t["summary"] + " " + t["description"][:400] for t in tickets
            )
            search_query = f"{query} {extra}"

        with st.spinner("Retrieving relevant chunks…"):
            results = retrieve(search_query, k=k, source=source_filter)

        if not results and not tickets:
            answer = "No relevant documents found. Try broadening your search or changing the source filter."
            st.markdown(answer)
            st.session_state.messages.append({"role": "assistant", "content": answer})
        else:
            context = _build_context(results)
            answer_container = st.empty()
            full_answer = ""
            for token in _stream_answer(query, context, model_name, tickets):
                full_answer += token
                answer_container.markdown(full_answer + "▌")
            answer_container.markdown(full_answer)

            if tickets:
                with st.expander(f"Jira tickets ({len(tickets)})"):
                    for t in tickets:
                        _render_ticket(t)

            if results:
                with st.expander(f"Sources ({len(results)})"):
                    _render_sources(results)

            st.session_state.messages.append({
                "role":    "assistant",
                "content": full_answer,
                "tickets": tickets,
                "sources": results,
            })
