"""The polite particle chosen on the Settings page: ครับ (male) or ค่ะ (female)."""

from __future__ import annotations


def polite(text: str, particle: str) -> str:
    """Put one of Nano's own fixed lines (written with male words) into the chosen particle.

    Only for those lines: it would corrupt what the user or an email actually said.
    """
    if particle != "ค่ะ":
        return text
    return text.replace("นะครับ", "นะคะ").replace("ครับ", "ค่ะ").replace("ผม", "ฉัน")
