import asyncio
import os
import wave
from pathlib import Path

import pytest
from livekit import rtc
from livekit.agents import APIConnectionError, APIConnectOptions, APIError
from livekit.agents.stt import SpeechEvent
from livekit.agents.stt import SpeechEventType as T

from nano.stt.asr import AsrSTT
from tests.fakes.typhoon_server import FakeTyphoonServer

NO_RETRY = APIConnectOptions(max_retry=0, timeout=2.0)
FIXTURES = Path(__file__).parent / "fixtures" / "audio"


def frames(seconds: float, rate: int = 48000):
    """Yield 10 ms mono frames of silence totalling `seconds`."""
    per_frame = rate // 100
    for _ in range(round(seconds * 100)):
        yield rtc.AudioFrame.create(rate, 1, per_frame)


async def collect(stream) -> list[SpeechEvent]:
    events: list[SpeechEvent] = []
    async with asyncio.timeout(10):
        async for ev in stream:
            events.append(ev)
    return events


async def run_utterances(
    stt: AsrSTT, durations: list[float], conn_options: APIConnectOptions | None = None
) -> list[SpeechEvent]:
    """Open one stream; for each duration push that much audio then flush; return all events."""
    kwargs = {"conn_options": conn_options} if conn_options is not None else {}
    stream = stt.stream(**kwargs)
    try:
        for seconds in durations:
            for frame in frames(seconds):
                stream.push_frame(frame)
            stream.flush()
        stream.end_input()  # end_input() sends one more flush: an empty final when idle
        evs = await collect(stream)
        if evs and evs[-1].type == T.FINAL_TRANSCRIPT and not evs[-1].alternatives[0].text:
            if len(evs) > 1 and evs[-2].type == T.END_OF_SPEECH:
                evs.pop()  # drop only the trailing end_input() artifact
        return evs
    finally:
        await stream.aclose()


async def test_stream_emits_interim_then_final():
    async with FakeTyphoonServer(final_transcript="พรุ่งนี้มีประชุมไหม", interim_every=2) as srv:
        evs = await run_utterances(AsrSTT(ws_url=srv.url), [0.5])
        types = [e.type for e in evs]
        assert types[0] == T.START_OF_SPEECH and T.INTERIM_TRANSCRIPT in types
        assert types[-2:] == [T.FINAL_TRANSCRIPT, T.END_OF_SPEECH]
        assert evs[-2].alternatives[0].text == "พรุ่งนี้มีประชุมไหม"
        upd = srv.session_updates[0]["session"]
        assert upd["type"] == "transcription"
        assert upd["audio"]["input"]["format"] == {"type": "audio/pcm", "rate": 16000}
        assert set(upd) == {"type", "audio"}
        assert abs(srv.audio_bytes[0] - 16000 * 2 // 2) <= 16000 * 2 // 100  # 0.5 s ±10 ms


async def test_empty_commit_emits_empty_final():
    # LiveKit's commit_user_turn waits for a FINAL_TRANSCRIPT event (even an empty one) and
    # otherwise blocks for the whole transcript_timeout; it ignores empty text afterwards.
    async with FakeTyphoonServer(final_transcript="") as srv:
        evs = await run_utterances(AsrSTT(ws_url=srv.url), [0.2])
        assert [e.type for e in evs][-2:] == [T.FINAL_TRANSCRIPT, T.END_OF_SPEECH]
        assert evs[-2].alternatives[0].text == ""


async def test_audio_is_batched_and_the_short_tail_is_not_lost():
    # LiveKit delivers very short frames; they are grouped, and the last group must still be sent.
    async with FakeTyphoonServer(final_transcript="ok") as srv:
        await run_utterances(AsrSTT(ws_url=srv.url), [1.05, 0.05])
        assert srv.appends[0] <= 7
        assert abs(srv.audio_bytes[0] - 1.05 * 32000) <= 320
        assert abs(srv.audio_bytes[1] - 0.05 * 32000) <= 320  # shorter than one batch


async def test_each_utterance_uses_new_connection():
    async with FakeTyphoonServer(final_transcript="สวัสดีครับ") as srv:
        evs = await run_utterances(AsrSTT(ws_url=srv.url), [0.3, 0.3])
        assert srv.connections == 2
        assert sum(e.type == T.FINAL_TRANSCRIPT for e in evs) == 2


async def test_recognize_batch_returns_final_transcript():
    async with FakeTyphoonServer(final_transcript="สวัสดีครับ") as srv:
        buffer = list(frames(0.3))
        ev = await AsrSTT(ws_url=srv.url).recognize(buffer, conn_options=NO_RETRY)
        assert ev.type == T.FINAL_TRANSCRIPT
        assert ev.alternatives[0].text == "สวัสดีครับ"
        assert srv.connections == 1
        assert abs(srv.audio_bytes[0] - 16000 * 2 * 3 // 10) <= 16000 * 2 // 100


async def test_flush_without_audio_opens_no_connection():
    async with FakeTyphoonServer(final_transcript="x") as srv:
        evs = await run_utterances(AsrSTT(ws_url=srv.url), [0.0])
        assert srv.connections == 0
        # a tap with no audio still resolves the commit wait with an empty final
        assert evs and all(
            e.type == T.FINAL_TRANSCRIPT and e.alternatives[0].text == "" for e in evs
        )


async def test_server_busy_raises_api_error():
    async with FakeTyphoonServer(final_transcript="x", busy=True) as srv:
        with pytest.raises(APIError):
            await run_utterances(AsrSTT(ws_url=srv.url), [0.3], conn_options=NO_RETRY)


async def test_unreachable_server_raises_connection_error():
    with pytest.raises(APIConnectionError):
        await run_utterances(
            AsrSTT(ws_url="ws://127.0.0.1:9/v1/realtime"), [0.1], conn_options=NO_RETRY
        )


@pytest.mark.integration
async def test_real_container_transcribes_fixture():
    ws_url = os.environ.get("ASR_WS_URL")
    if not ws_url:
        pytest.skip("ASR_WS_URL not set")
    wav_path = FIXTURES / "p1.wav"
    if not wav_path.exists():
        pytest.skip(f"{wav_path} not generated yet (Task 3)")
    common = pytest.importorskip("spikes.common")
    p1_text = "พรุ่งนี้มีประชุมอะไรบ้าง"

    with wave.open(str(wav_path), "rb") as w:
        assert w.getnchannels() == 1 and w.getsampwidth() == 2
        rate, pcm = w.getframerate(), w.readframes(w.getnframes())
    stt = AsrSTT(ws_url=ws_url)
    stream = stt.stream()
    try:
        step = rate // 100 * 2  # 10 ms of pcm16 mono
        for i in range(0, len(pcm), step):
            chunk = pcm[i : i + step]
            samples = len(chunk) // 2
            frame = rtc.AudioFrame(chunk, rate, 1, samples)
            stream.push_frame(frame)
        stream.end_input()  # flushes; an extra flush() would add an empty final
        evs = await collect(stream)
    finally:
        await stream.aclose()
    finals = [e for e in evs if e.type == T.FINAL_TRANSCRIPT]
    assert finals, "no final transcript"
    assert common.cer(p1_text, finals[-1].alternatives[0].text) < 0.35


def test_reports_the_model_and_that_there_are_no_interim_transcripts():
    stt = AsrSTT(ws_url="ws://unused")
    assert stt.model == "typhoon-asr-realtime"
    assert stt.capabilities.interim_results is False


def test_declares_manual_flush_so_manual_commits_flush_the_stream():
    # Without this, AgentSession.commit_user_turn pushes silence instead of flushing,
    # and the stream never sends input_audio_buffer.commit (found in S5).
    assert AsrSTT(ws_url="ws://unused").capabilities.manual_flush is True


async def test_the_chosen_model_and_boost_words_go_with_each_utterance():
    async with FakeTyphoonServer(final_transcript="ก") as srv:
        stt_ = AsrSTT(ws_url=srv.url)
        await run_utterances(stt_, [0.3])
        stt_.configure("poopeyasr", ["ภูมิ"])
        await run_utterances(stt_, [0.3])
    sent = [u["session"]["audio"]["input"]["transcription"] for u in srv.session_updates]
    assert sent == [{"model": "typhoon", "boost": []}, {"model": "poopeyasr", "boost": ["ภูมิ"]}]
    assert stt_.model == "paxa-poopeyasr-50m" and stt_.provider == "paxa"


async def test_a_recognizer_the_server_did_not_load_is_not_available():
    async with FakeTyphoonServer(models=["typhoon"]) as srv:
        stt_ = AsrSTT(ws_url=srv.url)
        assert await stt_.available("typhoon")
        assert not await stt_.available("poopeyasr")


async def test_availability_is_assumed_when_the_server_cannot_say():
    async with FakeTyphoonServer() as srv:
        assert await AsrSTT(ws_url=srv.url).available("poopeyasr")
    assert await AsrSTT(ws_url="ws://127.0.0.1:9/v1/realtime").available("poopeyasr")
