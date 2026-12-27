from nano.metrics import TurnTimer


def test_turn_timer_summary():
    t = TurnTimer()
    t.mark("release", 10.0)
    t.mark("transcript", 10.42)
    t.mark("first_audio", 11.3)
    assert t.summary() == {"asr_ms": 420, "total_ms": 1300}


def test_turn_timer_omits_missing():
    t = TurnTimer()
    t.mark("release", 1.0)
    assert t.summary() == {}


def test_turn_timer_reset_on_new_release():
    t = TurnTimer()
    t.mark("release", 1.0)
    t.mark("transcript", 1.5)
    t.mark("release", 5.0)
    assert t.summary() == {}


def test_turn_timer_has():
    t = TurnTimer()
    assert not t.has("release")
    t.mark("release", 1.0)
    assert t.has("release") and not t.has("first_audio")


def test_since_counts_from_a_mark(monkeypatch):
    t = TurnTimer()
    assert t.since("release") is None
    t.mark("release", 10.0)
    monkeypatch.setattr("nano.metrics.time.perf_counter", lambda: 11.5)
    assert t.since("release") == 1500
