import logging
import random
from typing import TYPE_CHECKING, cast

import discord
import sonolink
from discord.ext import commands
from sonolink import models as sl_models
from sonolink.gateway import (
    DisconnectTriggerType,
    PlayerDisconnectEvent,
    WebSocketClosedEvent,
)
from sonolink.gateway.event_models import (
    ReadyEvent,
    TrackExceptionEvent,
    TrackStartEvent,
    TrackStuckEvent,
)

from app.config.colors import COLOR_YELLOW
from app.config.music import MUSIC_TIPS
from app.response_handler import make_embed, send
from app.utils import format_exception_summary, is_same_track, make_now_playing_embed

if TYPE_CHECKING:
    from app.client import KexoBotClient
    from app.player_types import KexoPlayer

logger = logging.getLogger(__name__)


def is_bot_node_connected(bot: KexoBotClient) -> bool:
    return bot.state.is_node_ready(getattr(bot, "node", None))


def _resolve_failed_track(
    player: KexoPlayer, payload_track: sl_models.Playable
) -> sl_models.Playable:
    """Prefer the player's Playable (which carries requester extras) when it matches."""
    temp_current = getattr(player, "temp_current", None)
    if temp_current is not None and is_same_track(temp_current, payload_track):
        return temp_current
    if player.current is not None and is_same_track(player.current, payload_track):
        return player.current
    return payload_track


class Listeners(commands.Cog):
    """Handles various events from the sonolink library.

    This class listens for events such as track start, node ready, node disconnected,
    track exception, track stuck, and inactive player. It also handles voice state updates
    to manage player connections and disconnections based on user presence in voice channels.

    Parameters
    ----------
    bot: :class:`KexoBotClient`
        The bot instance that this cog is associated with.
    """

    def __init__(self, bot: KexoBotClient):
        self._bot = bot

    async def _reconnect_once(self) -> None:
        """Run ``connect_node()`` once, dropping overlapping callers."""

        if self._bot.reconnecting:
            return
        self._bot.reconnecting = True
        try:
            await self._bot.connect_node()
        finally:
            self._bot.reconnecting = False

    async def _handle_track_error_probe(
        self,
        player: sonolink.Player,
        payload_track: sl_models.Playable,
    ) -> bool:
        """Check switching state and exception probe; penalize node if neither applies.

        Returns True if the caller should return early (already handled), False otherwise.
        """
        # Check the exception probe FIRST (it runs while node_is_switching is True!)
        # so switch_node's _playback_probe_failed wakes up immediately on failure.
        data = self._bot.state.get_track_exception_probe(player.guild.id)
        if data:
            track, track_failed_event = data
            if is_same_track(track, payload_track):
                track_failed_event.set()
                return True

        # Ignore any other track errors while switching nodes for this guild
        return bool(self._bot.node_is_switching.get(player.guild.id))

    @commands.Cog.listener()
    async def on_sonolink_node_ready(self, payload: ReadyEvent) -> None:
        """This event is triggered when a sonolink node is ready.

        It checks if the bot is connected to the node and closes any unused nodes if necessary.

        Parameters
        ----------
        payload: :class:`NodeReadyEventPayload`
            The payload containing information about the node that is ready.
        """
        logger.info("[Sonolink] A node is ready (%s)", payload.node.uri)
        if self._bot.state.get_online_nodes() > 1 and is_bot_node_connected(self._bot):
            await self._bot.state.close_unused_nodes()

    @commands.Cog.listener()
    async def on_sonolink_node_close(self, node: sonolink.Node) -> None:
        """This event is triggered when a sonolink node is closed.

        It checks if the bot is connected to the node and attempts to reconnect if necessary.

        Parameters
        ----------
        node: :class:`sonolink.Node`
            The node that was closed.
        """
        if self._bot.node is node:
            self._bot.state.remove_node(node)
            logger.warning(
                f"[Sonolink] Node got disconnected, connecting new node. ({node.uri})"
            )
            self._bot.state.change_node_score(node.uri, -1)
            await self._reconnect_once()
        else:
            self._bot.state.remove_node(node)

    @commands.Cog.listener()
    async def on_sonolink_track_start(
        self, player: KexoPlayer, payload: TrackStartEvent
    ) -> None:
        """This event is triggered when a track starts playing.

        It sends a message to the text channel with the track information.

        Parameters
        ----------
        payload: :class:`TrackStartEventPayload`
            The payload containing information about the track that started playing.
        """
        if self._bot.node_is_switching.get(player.guild.id):
            return

        self._bot.state.change_node_score(player.node.uri, 1)

        started_track = payload.original or payload.track
        player.temp_current = started_track

        # Skip now-playing message if the command already sent it (e.g., /play on empty queue)
        if getattr(player, "_now_playing_sent", False):
            player._now_playing_sent = False
        else:
            await send(
                player.text_channel,
                embed=make_now_playing_embed(started_track),
            )

        if player.autoplay != sonolink.AutoPlayMode.ENABLED:
            history_count = len(player.queue.history or [])
            tip = MUSIC_TIPS.get(history_count)

            if tip and random.randint(0, 2) == 0:
                # Format the tip with dynamic values if needed
                formatted_tip = tip.format(
                    node_count=self._bot.state.get_available_nodes()
                )
                await player.text_channel.send(formatted_tip)

    @commands.Cog.listener()
    async def on_sonolink_websocket_closed(
        self, player: KexoPlayer, payload: WebSocketClosedEvent
    ) -> None:
        """This event is triggered when the websocket connection to the node is closed.

        It sends a message to the text channel and attempts to reconnect to the node.

        Parameters
        ----------
        payload: :class:`WebSocketClosedEventPayload`
            The payload containing information about the websocket closure.
        """
        # Ignore transient voice WS closures while switch_node is migrating the player.
        if self._bot.node_is_switching.get(player.guild.id):
            return

        # Disconnected either by admin or by the node itself, no need to attempt reconnection or switch nodes.
        if payload.by_remote and "Disconnected." in payload.reason:
            return

        if self._bot.state.get_online_nodes() == 0:
            await self._reconnect_once()
            return

        await send(
            player.text_channel,
            embed=make_embed(
                ":warning: Node is unresponsive, trying to connect to a new node in a moment"
                f"\n**Reason**: {payload.reason}"
                f"\n**Caused by discord**: {payload.by_remote}",
                color=COLOR_YELLOW,
            ),
        )
        self._bot.state.change_node_score(player.node.uri, -5)
        await self._bot.state.switch_node(player=player)
        player.should_respond = False

    @commands.Cog.listener()
    async def on_sonolink_track_exception(
        self, player: KexoPlayer, payload: TrackExceptionEvent
    ) -> None:
        """This event is triggered when a track encounters an exception.

        It sends a message to the text channel with the exception information.

        Parameters
        ----------
        payload: :class:`TrackExceptionEventPayload`
            The payload containing information about the track exception.
        """
        if await self._handle_track_error_probe(player, payload.track):
            return

        failed_track = _resolve_failed_track(player, payload.track)
        summary = format_exception_summary(payload.exception.message)
        logger.warning(
            "[Sonolink] Track exception on %s (%s): %s",
            player.node.uri,
            payload.exception.severity.value,
            summary,
        )
        self._bot.state.change_node_score(player.node.uri, -5)
        await self._bot.state.switch_node(
            player=player,
            play_after=True,
            track=failed_track,
            pre_switch_embed=make_embed(
                ":warning: An error occurred when playing song, trying to connect to a new node."
                f"\n**Message**: {summary}"
                f"\n**Severity**: {payload.exception.severity.value}",
                color=COLOR_YELLOW,
            ),
        )
        player.should_respond = False

    @commands.Cog.listener()
    async def on_sonolink_track_stuck(
        self, player: KexoPlayer, payload: TrackStuckEvent
    ) -> None:
        """This event is triggered when a track gets stuck.

        It sends a message to the text channel and attempts to switch nodes.

        Parameters
        ----------
        payload: :class:`TrackStuckEventPayload`
            The payload containing information about the track that got stuck.
        """
        if await self._handle_track_error_probe(player, payload.track):
            return

        await send(
            player.text_channel,
            embed=make_embed(
                ":warning: Track got stuck, trying to connect to a new node.",
                color=COLOR_YELLOW,
            ),
        )
        self._bot.state.change_node_score(player.node.uri, -5)
        await self._bot.state.switch_node(
            player=player,
        )
        player.should_respond = False

    @commands.Cog.listener()
    async def on_sonolink_player_disconnect(
        self, player: KexoPlayer, payload: PlayerDisconnectEvent
    ) -> None:
        """This event is triggered when a player gets disconnected due to inactivity.

        Parameters
        ----------
        player: :class:`sonolink.Player`
            The player that got disconnected.
        """
        if payload.trigger == DisconnectTriggerType.INACTIVITY and hasattr(
            player, "text_channel"
        ):
            await send(
                player.text_channel,
                embed=make_embed(
                    f"Left <#{player.channel.id}> after 10 minutes of inactivity."
                ),
            )

        if payload.extra_data:
            logger.info(
                f"[Sonolink] Player disconnected for guild {player.guild.id}, trigger: {payload.trigger}, extra_data: {payload.extra_data}"
            )

    # noinspection PyUnusedLocal
    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        """This event is triggered when a voice state update occurs.

        It checks if the user is the last one in the voice
        channel and disconnects the player if necessary.

        Parameters
        ----------
        member: :class:`discord.Member`
            The member whose voice state has changed.
        before: :class:`discord.VoiceState`
            The voice state before the change.
        after: :class:`discord.VoiceState`
            The voice state after the change.
        """
        if self._bot.node_is_switching.get(member.guild.id):
            return

        player = cast("KexoPlayer", member.guild.voice_client)
        if player is None:
            return

        if before.channel != player.channel and after.channel != player.channel:
            return

        if len(player.channel.members) == 1:
            await player.disconnect()
            await send(
                player.text_channel,
                embed=make_embed(f"Left <#{player.channel.id}>, no users in channel."),
            )


async def setup(bot: KexoBotClient) -> None:
    """Adds the Listeners cog to the bot."""
    await bot.add_cog(Listeners(bot))
