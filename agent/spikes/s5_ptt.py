"""Spike S5 — end-to-end push-to-talk against the running Nano agent.

Needs: `asr` + `livekit` compose services and `uv run python -m nano.main dev`.

    uv run python -m spikes.s5_ptt

Manual scenario not automated here: "ASR stopped". Run `docker compose stop asr`, hold PTT
for a few seconds (twice), then `docker compose start asr` and check that the next turn works
without reconnecting (an ASR outage must fail the turn, not close the AgentSession; see
`nano.main.MAX_UNRECOVERABLE_ERRORS`).
"""

from __future__ import annotations

import asyncio
import statistics
import time

import numpy as np
from livekit import api, rtc

from nano.config import load_settings
from spikes.common import FIXTURES, read_wav
from spikes.phrases import PHRASES

RMS_THRESHOLD = 500
FRAME_MS = 10


def rms(frame: rtc.AudioFrame) -> float:
    a = np.frombuffer(frame.data, dtype=np.int16).astype(np.float32)
    return float(np.sqrt(np.mean(a * a))) if a.size else 0.0


class AgentAudio:
    """Tracks the agent's audio level with timestamps."""

    def __init__(self) -> None:
        self.loud_at: float | None = None  # last time RMS > threshold
        self.first_loud_after: float | None = None
        self._armed_at: float | None = None

    def arm(self, t: float) -> None:
        self._armed_at = t
        self.first_loud_after = None

    async def run(self, track: rtc.Track) -> None:
        async for ev in rtc.AudioStream(track):
            now = time.perf_counter()
            if rms(ev.frame) > RMS_THRESHOLD:
                self.loud_at = now
                if self._armed_at is not None and self.first_loud_after is None and now > self._armed_at:
                    self.first_loud_after = now

    async def wait_first_loud(self, timeout: float) -> float | None:
        end = time.perf_counter() + timeout
        while time.perf_counter() < end:
            if self.first_loud_after:
                return self.first_loud_after
            await asyncio.sleep(0.005)
        return None

    async def wait_silence(self, quiet_s: float, timeout: float) -> float | None:
        """Returns the time audio went quiet (last loud frame) once quiet for quiet_s."""
        end = time.perf_counter() + timeout
        while time.perf_counter() < end:
            if self.loud_at and time.perf_counter() - self.loud_at >= quiet_s:
                return self.loud_at
            await asyncio.sleep(0.01)
        return None


async def publish_wav(source: rtc.AudioSource, path) -> None:
    pcm, rate = read_wav(path)
    samples = np.frombuffer(pcm, dtype=np.int16)
    step = rate * FRAME_MS // 1000
    for i in range(0, len(samples), step):
        chunk = samples[i : i + step]
        if len(chunk) < step:
            chunk = np.pad(chunk, (0, step - len(chunk)))
        await source.capture_frame(rtc.AudioFrame(chunk.tobytes(), rate, 1, step))
    await source.wait_for_playout()  # capture_frame returns while ~1 s is still queued
    await asyncio.sleep(float(__import__("os").environ.get("S5_RELEASE_MARGIN_S", "0.15")))  # margin before release


async def main() -> None:
    s = load_settings()
    room_name = f"s5-{int(time.time())}"
    token = (
        api.AccessToken(s.livekit_api_key, s.livekit_api_secret)
        .with_identity("harness")
        .with_grants(api.VideoGrants(room_join=True, room=room_name))
        .to_jwt()
    )
    room = rtc.Room()
    audio = AgentAudio()
    agent_identity: asyncio.Future[str] = asyncio.get_running_loop().create_future()
    transcripts: list[str] = []

    @room.on("participant_connected")
    def _p(p: rtc.RemoteParticipant):
        if p.kind == rtc.ParticipantKind.PARTICIPANT_KIND_AGENT and not agent_identity.done():
            agent_identity.set_result(p.identity)

    @room.on("track_subscribed")
    def _t(track: rtc.Track, pub, p: rtc.RemoteParticipant):
        if track.kind == rtc.TrackKind.KIND_AUDIO:
            asyncio.ensure_future(audio.run(track))

    def _on_transcription(reader: rtc.TextStreamReader, identity: str):
        async def read():
            transcripts.append(f"{identity}: {await reader.read_all()}")
        asyncio.ensure_future(read())

    room.register_text_stream_handler("lk.transcription", _on_transcription)

    await room.connect(s.livekit_url, token)
    for p in room.remote_participants.values():
        if p.kind == rtc.ParticipantKind.PARTICIPANT_KIND_AGENT and not agent_identity.done():
            agent_identity.set_result(p.identity)
    agent = await asyncio.wait_for(agent_identity, timeout=30)
    source = rtc.AudioSource(24000, 1, queue_size_ms=50)  # a mic has no 1 s send queue
    await room.local_participant.publish_track(
        rtc.LocalAudioTrack.create_audio_track("mic", source),
        rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE),
    )
    await asyncio.sleep(2.0)  # let the agent subscribe

    async def rpc(method: str) -> str:
        return await room.local_participant.perform_rpc(
            destination_identity=agent, method=method, payload="", response_timeout=15.0
        )

    # empty tap: press and release at once. end_turn must return quickly (an empty final
    # resolves LiveKit's commit wait); without it, it blocks for the 2.5 s commit timeout.
    await rpc("start_turn")
    t_tap = time.perf_counter()
    heard = await rpc("end_turn")
    print(f"empty tap: end_turn returned {heard!r} in {(time.perf_counter() - t_tap) * 1000:.0f} ms (want < 500)")

    rows = []
    for pid, text in PHRASES[:5]:
        transcripts.clear()
        await rpc("start_turn")
        await publish_wav(source, FIXTURES / f"{pid}.wav")
        t_release = time.perf_counter()
        audio.arm(t_release)
        heard = await rpc("end_turn")
        first = await audio.wait_first_loud(timeout=30)
        await audio.wait_silence(quiet_s=1.5, timeout=60)
        total = (first - t_release) * 1000 if first else None
        rows.append((pid, heard, total, " / ".join(transcripts)[-160:]))

    # barge-in: speak p1, interrupt 0.5 s into the reply
    await rpc("start_turn")
    await publish_wav(source, FIXTURES / "p1.wav")
    audio.arm(time.perf_counter())
    await rpc("end_turn")
    first = await audio.wait_first_loud(timeout=30)
    barge_ms = None
    if first:
        await asyncio.sleep(0.5)
        t_barge = time.perf_counter()
        await rpc("start_turn")
        quiet_at = await audio.wait_silence(quiet_s=0.1, timeout=5)
        barge_ms = (quiet_at - t_barge) * 1000 if quiet_at else None
        await rpc("cancel_turn")

    print("| phrase | ASR transcript (end_turn) | release→first audio ms | transcripts (tail) |\n|---|---|---|---|")
    for pid, heard, total, tr in rows:
        print(f"| {pid} | {heard} | {f'{total:.0f}' if total else 'no audio'} | {tr} |")
    totals = [r[2] for r in rows if r[2]]
    if totals:
        print(f"\nmedian release→first audio {statistics.median(totals):.0f} ms (n={len(totals)})")
    print(f"barge-in: audio stopped {barge_ms:.0f} ms after start_turn" if barge_ms is not None else "barge-in: not measured")
    await room.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
