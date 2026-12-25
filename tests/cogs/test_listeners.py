from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any, cast

import discord
import sonolink
from sonolink import models as sl_models
from sonolink.gateway.event_models import TrackStartEvent

from app.cogs.listeners import Listeners


async def test_on_sonolink_track_start_uses_payload_track_over_stale_current() -> None:
    sent_embeds: list[discord.Embed] = []

    class FakeChannel:
        async def send(self, *args: Any, **kwargs: Any) -> None:
            embed = kwargs.get("embed")
            if isinstance(embed, discord.Embed):
                sent_embeds.append(embed)

    old_track = cast(
        sl_models.Playable,
        SimpleNamespace(
            title="Old Track",
            uri="https://example.com/old",
            artwork=None,
            autoplay=False,
            extras=SimpleNamespace(requester_name="alice", requester_avatar=None),
        ),
    )
    new_track = cast(
        sl_models.Playable,
        SimpleNamespace(
            title="New Track",
            uri="https://example.com/new",
            artwork=None,
            autoplay=True,
            extras=SimpleNamespace(),
        ),
    )

    state = SimpleNamespace(
        change_node_score=lambda uri, delta: None,
        get_available_nodes=lambda: 1,
    )
    bot = SimpleNamespace(node_is_switching={}, state=state)
    player = SimpleNamespace(
        guild=SimpleNamespace(id=123),
        node=SimpleNamespace(uri="http://lavalink:2333"),
        current=old_track,
        temp_current=old_track,
        text_channel=FakeChannel(),
        autoplay=sonolink.AutoPlayMode.DISABLED,
        queue=SimpleNamespace(history=[]),
        _now_playing_sent=False,
    )
    payload = cast(
        TrackStartEvent,
        SimpleNamespace(original=new_track, track=new_track),
    )

    cog = Listeners(cast(Any, bot))
    await cog.on_sonolink_track_start(cast(Any, player), payload)

    assert len(sent_embeds) == 1
    assert "New Track" in (sent_embeds[0].description or "")
    assert player.temp_current is new_track


async def test_track_error_probe_triggers_even_while_switching() -> None:
    probe_event = asyncio.Event()
    track = cast(
        sl_models.Playable,
        SimpleNamespace(title="Track 1", encoded="enc-1"),
    )
    state = SimpleNamespace(
        get_track_exception_probe=lambda guild_id: (track, probe_event),
    )
    bot = SimpleNamespace(node_is_switching={123: True}, state=state)
    player = SimpleNamespace(guild=SimpleNamespace(id=123))

    cog = Listeners(cast(Any, bot))
    handled = await cog._handle_track_error_probe(cast(Any, player), track)

    assert handled is True
    assert probe_event.is_set() is True
