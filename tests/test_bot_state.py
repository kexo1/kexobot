from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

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


async def test_switch_node_restores_autoskipped_track_and_replays_failed_track() -> (
    None
):
    track_1 = cast(
        sonolink.models.Playable,
        SimpleNamespace(title="Track 1", encoded="enc-1", autoplay=False),
    )
    track_2 = cast(
        sonolink.models.Playable,
        SimpleNamespace(title="Track 2", encoded="enc-2", autoplay=False),
    )
    track_3 = cast(
        sonolink.models.Playable,
        SimpleNamespace(title="Track 3", encoded="enc-3", autoplay=False),
    )

    class FakeQueue:
        def __init__(self) -> None:
            self.items: list[sonolink.models.Playable] = [track_3]
            self.current_track: sonolink.models.Playable | None = track_2

        def __iter__(self) -> Any:
            return iter(self.items)

        def put_at(self, index: int, item: sonolink.models.Playable) -> None:
            self.items.insert(index, item)

        def put(self, tracks: list[sonolink.models.Playable]) -> int:
            self.items.extend(tracks)
            return len(tracks)

        def clear(self) -> None:
            self.items.clear()

    played: list[tuple[sonolink.models.Playable, int]] = []
    moved_to: list[str] = []
    stopped = False
    queue = FakeQueue()

    class FakePlayer:
        guild = SimpleNamespace(id=999)
        node = SimpleNamespace(uri="http://broken:2333")
        autoplay = sonolink.AutoPlayMode.DISABLED
        temp_current: sonolink.models.Playable | None = track_1
        text_channel = SimpleNamespace(send=lambda **_: None)

        def __init__(self) -> None:
            self.queue = queue

        @property
        def current(self) -> sonolink.models.Playable | None:
            return self.queue.current_track

        async def stop(self) -> None:
            nonlocal stopped
            stopped = True
            self.queue.current_track = None

        async def update(self, **_: Any) -> None:
            return None

        async def move_to(self, target_node: Any) -> None:
            assert self.queue.current_track is None
            moved_to.append(target_node.uri)
            self.node = target_node

        async def play(self, track: sonolink.models.Playable, start: int = 0) -> None:
            played.append((track, start))
            self.queue.current_track = track

    new_node = SimpleNamespace(uri="http://healthy:2333")

    async def fake_connect_node(**_: Any) -> Any:
        return new_node

    fake_bot = SimpleNamespace(
        node=None,
        sonolink_client=SimpleNamespace(nodes=[]),
        cached_lavalink_servers={
            "http://broken:2333": {"password": "pw", "score": 0, "ping": 1},
            "http://healthy:2333": {"password": "pw", "score": 0, "ping": 1},
        },
        track_exceptions={},
        node_is_switching={},
        connect_node=fake_connect_node,
    )
    state = BotState(cast(_BotProtocol, fake_bot))
    player = FakePlayer()

    result = await state.switch_node(
        player=cast(Any, player),
        play_after=True,
        send_success_message=False,
        send_failure_message=False,
        track=track_1,
    )

    assert result is new_node
    assert stopped is True
    assert moved_to == ["http://healthy:2333"]
    assert played == [(track_1, 0)]
    assert queue.items == [track_2, track_3]
    assert player.current is track_1
    assert fake_bot.node_is_switching[999] is False


async def test_switch_node_disconnects_when_voice_channel_is_empty() -> None:
    disconnected = False

    class EmptyChannelPlayer:
        guild = SimpleNamespace(id=777)
        node = SimpleNamespace(uri="http://broken:2333")
        autoplay = sonolink.AutoPlayMode.DISABLED
        channel = SimpleNamespace(members=[SimpleNamespace(bot=True)])
        current = None
        temp_current = None
        queue = SimpleNamespace()
        text_channel = SimpleNamespace(send=lambda **_: None)

        async def update(self, **_: Any) -> None:
            return None

        async def disconnect(self) -> None:
            nonlocal disconnected
            disconnected = True

    fake_bot = SimpleNamespace(
        node=None,
        sonolink_client=SimpleNamespace(nodes=[]),
        cached_lavalink_servers={},
        track_exceptions={},
        node_is_switching={},
        connect_node=lambda **_: None,
    )
    state = BotState(cast(_BotProtocol, fake_bot))

    result = await state.switch_node(
        player=cast(Any, EmptyChannelPlayer()),
        play_after=True,
        send_success_message=False,
        send_failure_message=False,
    )

    assert result is None
    assert disconnected is True
    assert fake_bot.node_is_switching[777] is False


async def test_switch_node_skips_track_after_too_many_failed_nodes() -> None:
    skipped = False
    track_1 = cast(
        sonolink.models.Playable,
        SimpleNamespace(title="Geo Blocked", encoded="enc-blocked", autoplay=False),
    )

    class FakePlayer:
        guild = SimpleNamespace(id=888)
        node = SimpleNamespace(uri="http://node4:2333")
        autoplay = sonolink.AutoPlayMode.DISABLED
        current = track_1
        temp_current = track_1
        queue = SimpleNamespace()
        text_channel = SimpleNamespace(send=lambda **_: None)

        async def update(self, **_: Any) -> None:
            return None

        async def skip(self) -> None:
            nonlocal skipped
            skipped = True

    fake_bot = SimpleNamespace(
        node=None,
        sonolink_client=SimpleNamespace(nodes=[]),
        cached_lavalink_servers={},
        track_exceptions={},
        node_is_switching={},
        connect_node=lambda **_: None,
    )
    state = BotState(cast(_BotProtocol, fake_bot))
    state._track_failed_nodes[(888, "enc-blocked")] = {
        "http://node1:2333",
        "http://node2:2333",
        "http://node3:2333",
    }

    result = await state.switch_node(
        player=cast(Any, FakePlayer()),
        play_after=True,
        send_success_message=False,
        send_failure_message=False,
        track=track_1,
    )

    assert result is None
    assert skipped is True
    assert fake_bot.node_is_switching[888] is False
