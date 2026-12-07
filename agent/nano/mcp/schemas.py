"""Model-facing trimmed schemas for workspace-mcp tools."""

HIDDEN_PARAMS = frozenset({"user_google_email"})

_MAIL_WRITE = ["to", "subject", "body", "thread_id"]

KEPT_PARAMS: dict[str, list[str]] = {
    "manage_event": [
        "action", "event_id", "summary", "start_time", "end_time",
        "attendees", "location", "description",
    ],
    "send_gmail_message": _MAIL_WRITE,
    "draft_gmail_message": _MAIL_WRITE,
    "search_gmail_messages": ["query", "page_size"],
    "get_events": ["time_min", "time_max", "query", "max_results"],
    "query_freebusy": ["time_min", "time_max"],
    "get_gmail_message_content": ["message_id"],
    "get_gmail_messages_content_batch": ["message_ids"],
    "get_gmail_thread_content": ["thread_id"],
    "search_contacts": ["query"],
}

FIXED_ARGS: dict[str, dict] = {"search_gmail_messages": {"include_headers": True}}

MANAGE_EVENT_ACTIONS = ("create", "update", "delete")
MAX_DESCRIPTION_CHARS = 400


def _first_paragraph(text: str) -> str:
    text = (text or "").strip()
    return text.split("\n\n", 1)[0].strip()[:MAX_DESCRIPTION_CHARS]


def model_schema(name: str, description: str, server_schema: dict) -> dict:
    kept = [p for p in KEPT_PARAMS[name] if p not in HIDDEN_PARAMS]
    server_props = server_schema.get("properties", {})
    properties = {p: dict(server_props[p]) for p in kept if p in server_props}
    if name == "manage_event" and "action" in properties:
        properties["action"]["enum"] = list(MANAGE_EVENT_ACTIONS)
    required = [r for r in server_schema.get("required", []) if r in properties]
    return {
        "name": name,
        "description": _first_paragraph(description),
        "parameters": {"type": "object", "properties": properties, "required": required},
    }


def call_args(name: str, model_args: dict) -> dict:
    kept = set(KEPT_PARAMS[name])
    args = {k: v for k, v in model_args.items() if k in kept and v is not None}
    args.update(FIXED_ARGS.get(name, {}))
    return args
