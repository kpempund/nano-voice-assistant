from spikes.common import cer, read_wav, write_wav


def test_cer_identical_is_zero():
    assert cer("พรุ่งนี้มีประชุม", "พรุ่งนี้ มีประชุม ") == 0.0


def test_cer_one_substitution():
    assert cer("abcd", "abed") == 0.25


def test_wav_roundtrip(tmp_path):
    pcm = (b"\x01\x00\xff\x7f") * 100
    write_wav(tmp_path / "a.wav", pcm, 24000)
    assert read_wav(tmp_path / "a.wav") == (pcm, 24000)
