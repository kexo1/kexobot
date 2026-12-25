from __future__ import annotations

from types import SimpleNamespace
from typing import cast

from sonolink import models as sl_models

from app.music.playback import get_search_prefix
from app.utils import fix_audio_title, format_exception_summary, strip_text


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


def test_strip_text() -> None:
    assert strip_text("Game Key Giveaway", ("Key", "Giveaway")) == "Game"


def test_format_exception_summary_strips_java_stacktrace() -> None:
    raw = (
        "(yts.version: abc123) All clients failed to load the item.\n\n"
        "Client [TVHTML5] failed: This video is not available\n"
        "\tat dev.lavalink.youtube.Client.java:77"
    )
    assert (
        format_exception_summary(raw)
        == "(yts.version: abc123) All clients failed to load the item."
    )
    assert format_exception_summary(None) == "Unknown error"


def test_get_search_prefix() -> None:
    assert (
        get_search_prefix("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "ytsearch"
    )
    assert (
        get_search_prefix("https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT")
        == "spsearch"
    )
    assert get_search_prefix("just a song name") is None
