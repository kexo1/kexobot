from __future__ import annotations

from types import SimpleNamespace
from typing import cast

import sonolink

from app.bot_state import BotState, _BotProtocol


def _make_state() -> BotState:
    fake_bot = SimpleNamespace(
        node=None,
        sonolink_client=SimpleNamespace(nodes=[]),
        cached_lavalink_servers={
            "http://lavalink:2333": {"password": "pw", "score": 0, "ping": 1}
        },
        track_exceptions={},
        node_is_switching={},
    )
    return BotState(cast(_BotProtocol, fake_bot))


def test_is_node_ready_validates_connected_session_and_reconnecting() -> None:
    state = _make_state()

    ready_node = cast(
        sonolink.Node,
        SimpleNamespace(
            is_connected=True,
            _is_reconnecting=False,
            _resume_session="abc123",
        ),
    )
    stuck_node = cast(
        sonolink.Node,
        SimpleNamespace(
            is_connected=True,
            _is_reconnecting=True,
            _resume_session="abc123",
        ),
    )
    no_session_node = cast(
        sonolink.Node,
        SimpleNamespace(
            is_connected=True,
            _is_reconnecting=False,
            _resume_session=None,
        ),
    )

    assert state.is_node_ready(None) is False
    assert state.is_node_ready(ready_node) is True
    assert state.is_node_ready(stuck_node) is False
    assert state.is_node_ready(no_session_node) is False


def test_change_node_score_updates_cached_entry() -> None:
    state = _make_state()
    state.change_node_score("http://lavalink:2333", -5)
    assert state.get_node_score("http://lavalink:2333") == -5
    assert state.get_node_score("http://missing:2333") is None
