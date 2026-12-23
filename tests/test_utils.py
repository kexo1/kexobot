from __future__ import annotations

from types import SimpleNamespace
from typing import cast

from sonolink import models as sl_models

from app.music.playback import get_search_prefix
from app.utils import average, fix_audio_title, strip_text


def test_fix_audio_title_escapes_brackets_and_strips_markers() -> None:
    track = cast(
        sl_models.Playable,
        SimpleNamespace(
            title="Flower In A Hurricane [From GTAVI:...;*",
            uri="https://www.youtube.com/watch?v=JWxoRY7AFSw",
        ),
    )
    assert fix_audio_title(track) == r"Flower In A Hurricane \[From GTAVI:..."


def test_fix_audio_title_falls_back_to_uri_for_unknown_title() -> None:
    track = cast(
        sl_models.Playable,
        SimpleNamespace(
            title="Unknown title",
            uri="https://example.com/stream",
        ),
    )
    assert fix_audio_title(track) == "example.comstream"


def test_strip_text_and_average() -> None:
    assert strip_text("Game Key Giveaway", ("Key", "Giveaway")) == "Game"
    assert average([10, 20, 30]) == 20.0


def test_get_search_prefix() -> None:
    assert (
        get_search_prefix("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "ytsearch"
    )
    assert (
        get_search_prefix("https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT")
        == "spsearch"
    )
    assert get_search_prefix("just a song name") is None
