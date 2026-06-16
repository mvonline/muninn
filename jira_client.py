import os
import logging
from requests import Session
from requests.auth import HTTPBasicAuth

log = logging.getLogger(__name__)

_session: Session | None = None


def _get_session() -> Session:
    global _session
    if _session is None:
        username = os.getenv("CONFLUENCE_USERNAME", "")
        api_key = os.getenv("CONFLUENCE_API_KEY", "")
        s = Session()
        s.auth = HTTPBasicAuth(username, api_key)
        s.headers.update({"Accept": "application/json"})
        _session = s
    return _session


def _adf_to_text(node) -> str:
    """Recursively extract plain text from Atlassian Document Format (ADF)."""
    if not node or not isinstance(node, dict):
        return ""
    if node.get("type") == "text":
        return node.get("text", "")
    parts = []
    for child in node.get("content", []):
        part = _adf_to_text(child)
        if part:
            parts.append(part)
    sep = "\n" if node.get("type") in ("paragraph", "heading", "bulletList", "listItem", "codeBlock") else " "
    return sep.join(parts)


def fetch_ticket(ticket_id: str) -> dict | None:
    """
    Fetch a Jira issue by key (e.g. "PROJ-123").
    Returns a dict or None if Jira is not configured / ticket not found.
    """
    base_url = os.getenv("JIRA_URL", "").rstrip("/")
    if not base_url:
        log.debug("JIRA_URL not set — skipping Jira fetch")
        return None

    try:
        resp = _get_session().get(
            f"{base_url}/rest/api/3/issue/{ticket_id}",
            timeout=10,
        )
    except Exception as exc:
        log.warning("Jira request failed for %s: %s", ticket_id, exc)
        return None

    if resp.status_code == 404:
        log.info("Jira ticket %s not found", ticket_id)
        return None
    if not resp.ok:
        log.warning("Jira returned %s for %s", resp.status_code, ticket_id)
        return None

    data = resp.json()
    fields = data.get("fields", {})
    raw_desc = fields.get("description") or {}

    return {
        "id":          ticket_id,
        "summary":     fields.get("summary", ""),
        "description": _adf_to_text(raw_desc).strip(),
        "status":      (fields.get("status") or {}).get("name", ""),
        "type":        (fields.get("issuetype") or {}).get("name", ""),
        "priority":    (fields.get("priority") or {}).get("name", ""),
        "labels":      fields.get("labels", []),
        "assignee":    ((fields.get("assignee") or {}).get("displayName", "")),
        "url":         f"{base_url}/browse/{ticket_id}",
    }
