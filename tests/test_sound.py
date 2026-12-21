import json, subprocess
from conftest import HOME, make_video
from clipbot import sound, studio


def _streams(p):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(p)], capture_output=True, text=True).stdout
    return {s["codec_type"] for s in json.loads(out)["streams"]}


def test_mix_variants(tmp_path):
    sound.make_starter_pack(studio.STARTER)
    v = make_video(tmp_path / "v.mp4", 8)
    music = studio.STARTER / "riser.wav"
    fx = [(0.05, studio.STARTER / "boom.wav"), (3.0, studio.STARTER / "ding.wav")]
    for kw in ({}, {"music": music}, {"music": music, "sound_only": True}, {"music": music, "music_start": 2.0}):
        out = tmp_path / f"o{len(kw)}{kw.get('sound_only', '')}.mp4"
        sound.mix(v, out, kw.get("music"), 18, fx, kw.get("music_start", 0.0), kw.get("sound_only", False))
        assert out.exists() and _streams(out) == {"video", "audio"}
    assert sound.loudest_moment(v) is not None
