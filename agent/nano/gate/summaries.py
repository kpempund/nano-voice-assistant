"""Thai one-line summaries of write actions, shown and read back before confirming."""

from __future__ import annotations


class UnsupportedAction(ValueError):
    """The tool/action is not one the gate knows how to summarize (and so not allowed)."""


def _mail(verb: str, args: dict) -> str:
    return f"{verb}ถึง {args.get('to', '')} เรื่อง {args.get('subject', '')}"


def _event(args: dict) -> str:
    action = args.get("action")
    name = args.get("summary") or args.get("event_id") or ""
    start, end = args.get("start_time"), args.get("end_time")
    if action == "create":
        text = f"สร้างนัด {name} {start} ถึง {end}"
        attendees = args.get("attendees")
        if attendees:
            text += f" และส่งคำเชิญถึง {', '.join(attendees)}"
        return text
    if action == "update":
        text = f"แก้ไขนัด {name}"
        if start and end:
            text += f" เป็น {start} ถึง {end}"
        return text
    if action == "delete":
        return f"ลบนัด {name}"
    raise UnsupportedAction(f"manage_event action {action!r} is not supported")


def summarize(tool: str, args: dict) -> tuple[str, dict]:
    """Return (summary_th, details). Raises UnsupportedAction for anything else."""
    if tool == "send_gmail_message":
        text = _mail("ส่งอีเมล", args)
        if args.get("thread_id"):
            text += " (ตอบกลับในเธรดเดิม)"
    elif tool == "draft_gmail_message":
        text = _mail("บันทึกฉบับร่าง", args)
    elif tool == "manage_event":
        text = _event(args)
    else:
        raise UnsupportedAction(f"tool {tool!r} is not a supported write action")
    return text, dict(args)
