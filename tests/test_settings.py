from clipbot import product


def test_mask_round_trip_keeps_real_key():  # F1
    product.save_settings({"uploadpost_key": "realkey1234", "ai_key": "sk-ant-abcd"})
    pub = product.public_settings(product.load_settings())
    assert pub["uploadpost_key"] == "\u2022\u2022\u2022\u20221234"
    product.save_settings({"uploadpost_key": pub["uploadpost_key"], "ai_key": pub["ai_key"]})
    s = product.load_settings()
    assert s["uploadpost_key"] == "realkey1234" and s["ai_key"] == "sk-ant-abcd"


def test_bad_values_are_clamped_or_ignored():  # F6
    product.save_settings({"clips_per_video": "99", "min_seconds": 50, "max_seconds": 20,
                           "caption_color": "red", "whisper_model": "huge", "music_volume": "abc", "nope": 1})
    s = product.load_settings()
    assert s["clips_per_video"] == 12 and s["min_seconds"] < s["max_seconds"]
    assert s["caption_color"] == "#FFE600" and s["whisper_model"] == "small" and "nope" not in s


def test_no_source_file_has_a_bom_or_mojibake():
    from pathlib import Path
    root = Path(product.PKG)
    for f in list(root.rglob("*.py")) + [root / "ui.html"]:
        b = f.read_bytes()
        assert not b.startswith(b"\xef\xbb\xbf"), f
        assert "\u00e2\u20ac" not in b.decode("utf-8"), f
