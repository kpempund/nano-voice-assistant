"""The voices each engine offers, with each voice's gender ("f" or "m").

Keep in step with web/src/components/settings/voices.ts; the Wayu names also with
services/wayu-tts/serve.py.
"""

from __future__ import annotations

_PAXA_FEMALE = (
    "nomyen foithong sanaechan tubtimkrob bualoi lukchup lodchong woon tomyum khanomchan cookie "
    "mocha taohuay saku thongyod baitoey matum nammanao salim miangkham todmun namprik chormuang "
    "makham puifai tako"
)
_PAXA_MALE = (
    "khanomkrok massaman thongek panang oliang mooping sangkaya khaoniao kaprao latte espresso "
    "oolong satay kluaytod hormok khaotom krayasat khaijiao chuchi krongkraeng khaolam plathu "
    "kaengphet kaengpa"
)
_WAYU = (
    "f_elderly_low f_elderly_soft f_mid_clear f_mid_warm f_teen_bright f_young_bright "
    "f_young_clear f_young_warm m_elderly_deep m_mid_warm m_teen_bright m_young_clear"
)

# Paxa TTS Flash v2's catalog
PAXA_VOICES: dict[str, str] = {
    **dict.fromkeys(_PAXA_FEMALE.split(), "f"),
    **dict.fromkeys(_PAXA_MALE.split(), "m"),
}
WAYU_VOICES: dict[str, str] = {voice: voice[0] for voice in _WAYU.split()}
