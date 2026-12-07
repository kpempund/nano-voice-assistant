"""Shape raw workspace-mcp text results for the LLM and parse them into UI cards.

Parsers work on the raw text (before clean) and return [] on anything unexpected.
"""

import re

AUTH_REQUIRED_MARKER = "ACTION REQUIRED: Google Authentication"

_USAGE_MARKER = "💡 USAGE"  # only a line that starts with it is the server's footer
_LINK_LINE = re.compile(r"^\s*(?:Web Link|Thread Link|Link):")
_INLINE_LINK = re.compile(r"\s*\|\s*Link:.*$")

_EVENT = re.compile(
    r'^\s*-\s*"(?P<title>.*)"\s*\(Starts:\s*(?P<start>\S+?)\s*(?:\[[^\]]*\])?\s*,'
    r"\s*Ends:\s*(?P<end>\S+?)\s*(?:\[[^\]]*\])?\s*\)(?P<extra>.*?)\bID:\s*(?P<id>\S+)"
)
_MSG_ID = re.compile(r"^\s*\d+\.\s*Message ID:\s*(?P<id>\S+)")
_UNTRUSTED_TAG = re.compile(r"(?i)<\s*(/?)\s*untrusted_mail_data")
_MAIL_FIELDS = {"Subject": "subject", "From": "sender", "Date": "date"}


def is_auth_required(text: str) -> bool:
    return AUTH_REQUIRED_MARKER in text


def clean(text: str) -> str:
    out: list[str] = []
    for line in text.splitlines():
        if line.lstrip().startswith(_USAGE_MARKER):
            break
        if _LINK_LINE.match(line):
            continue
        out.append(_INLINE_LINK.sub("", line))
    return "\n".join(out).strip()


def trim(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return f"{text[:max_chars]}\n[ตัดเหลือ {max_chars} จาก {len(text)} ตัวอักษร]"


def wrap_untrusted(text: str) -> str:
    text = _UNTRUSTED_TAG.sub(r"<untrusted_mail_data_escaped", text)
    return f"<untrusted_mail_data>\n{text}\n</untrusted_mail_data>"


def shape_result(text: str, *, domain: str, max_chars: int) -> str:
    shaped = trim(clean(text), max_chars)
    return wrap_untrusted(shaped) if domain == "mail" else shaped


def parse_event_items(text: str) -> list[dict]:
    items = []
    for line in text.splitlines():
        m = _EVENT.match(line)
        if m and "Status: cancelled" not in m.group("extra"):
            items.append(
                {k: m.group(k) for k in ("title", "start", "end", "id")}
            )
    return items


def parse_email_items(text: str) -> list[dict]:
    items: list[dict] = []
    current: dict | None = None
    for line in text.splitlines():
        m = _MSG_ID.match(line)
        if m:
            current = {"id": m.group("id"), "subject": "", "sender": "", "date": ""}
            items.append(current)
            continue
        if current is None:
            continue
        key, sep, value = line.strip().partition(":")
        if sep and key in _MAIL_FIELDS:
            current[_MAIL_FIELDS[key]] = value.strip()
    return items
