from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol, cast, runtime_checkable

import discord
import sonolink
from sonolink.models import AutoPlaySettings, CacheSettings, InactivitySettings

from app.config.colors import COLOR_GREEN, COLOR_RED
from app.data.bot_data import NodeCacheEntry
from app.player_types import KexoPlayer
from app.utils import is_same_track

logger = logging.getLogger(__name__)


@runtime_checkable
class _BotProtocol(Protocol):
    """Minimal bot interface required by BotState operations.

    Defined as a Protocol to avoid importing ``KexoBotClient`` from
    ``app.client``, which would create a cyclic import chain.
    """

    node: sonolink.Node | None
    sonolink_client: sonolink.Client
    cached_lavalink_servers: dict[str, NodeCacheEntry]
    track_exceptions: dict[int, tuple[sonolink.models.Playable | None, asyncio.Event]]
    close_nodes_lock: asyncio.Lock
    connect_node_lock: asyncio.Lock
    node_is_switching: dict[int, bool]
    connect_node: Callable[..., Awaitable[sonolink.Node | None]]


class _HasID(Protocol):
    id: int


def _drain_task_exception(task: asyncio.Task[Any]) -> None:
    """Consume a finished task's exception so asyncio stops warning about it."""
    with contextlib.suppress(BaseException):
        task.exception()


@dataclass(slots=True)
class BotState:
    bot: _BotProtocol
    _track_failed_nodes: dict[tuple[int, str], set[str]] = field(default_factory=dict)

    def clear_track_failures(self, guild_id: int) -> None:
        """Forget per-track failed node history for ``guild_id``."""
        for key in [k for k in self._track_failed_nodes if k[0] == guild_id]:
            self._track_failed_nodes.pop(key, None)

    def _get_track_failures(
        self, guild_id: int, track: sonolink.models.Playable | None
    ) -> set[str]:
        encoded = getattr(track, "encoded", None)
        if not isinstance(encoded, str) or not encoded:
            return set()
        if len(self._track_failed_nodes) >= 64:
            self._track_failed_nodes.clear()
        return self._track_failed_nodes.setdefault((guild_id, encoded), set())

    def change_node_score(self, node_uri: str, delta: int) -> None:
        """Apply score delta to cached Lavalink node.

        Parameters
        ----------
        node_uri: str
            URI of the node in the cache.
        delta: int
            Score delta to apply. Negative values punish node score.

        Notes
        -----
        Score +1 = successful track load
        Score -1 = node closed
        Score -5 = track exception or stuck
        Score -20 = failed voice connection attempt
        """
        node_entry = self.bot.cached_lavalink_servers.get(node_uri)
        if not node_entry:
            return
        node_entry["score"] += delta

    def is_node_ready(self, node: sonolink.Node | None) -> bool:
        """Return ``True`` when ``node`` is connected, has a READY session, and isn't stuck reconnecting."""
        return bool(
            node is not None
            and node.is_connected
            and not getattr(node, "_is_reconnecting", False)
            and getattr(node, "_resume_session", None) is not None
        )

    def get_online_nodes(self) -> int:
        """Get the number of online lavalink nodes,
        returns ``int`` of online nodes.
        """
        return len(
            [
                node
                for node in self.bot.sonolink_client.nodes
                if self.is_node_ready(node)
            ]
        )

    def get_available_nodes(self) -> int:
        """Get the number of available lavalink nodes.

        Returns the count of cached lavalink nodes.
        """
        return (
            len(self.bot.cached_lavalink_servers)
            if self.bot.cached_lavalink_servers
            else 0
        )

    async def close_unused_nodes(self) -> None:
        """Clear unused lavalink nodes.

        This function will check if there are any lavalink nodes
        that are not being used and will close them.
        """
        async with self.bot.close_nodes_lock:
            nodes: list[sonolink.Node] = list(self.bot.sonolink_client.nodes)
            for node in nodes:
                if len(self.bot.sonolink_client.nodes) == 1:
                    break

                if self.is_node_ready(node):
                    continue

                # Only nodes still mid-handshake need an explicit close; already
                # disconnected probe nodes would just raise "not connected yet".
                await self.close_and_remove_node(node)
                logger.info("[Sonolink] Closed and removed unused node: %s", node.uri)

    def remove_node(self, node: sonolink.Node) -> None:
        """Remove ``node`` from the sonolink client and drain its close task."""
        if self.bot.node is node:
            self.bot.node = None

        client = self.bot.sonolink_client
        client.remove_node(node.id)
        node_tasks: dict[str, asyncio.Task[Any]] = getattr(client, "_node_tasks", {})
        task = node_tasks.get(node.id)
        if task is not None:
            task.add_done_callback(_drain_task_exception)

    async def close_and_remove_node(self, node: sonolink.Node) -> None:
        """Close and unregister a node that failed to connect or is unhealthy."""
        if self.bot.node is node:
            self.bot.node = None

        if node.is_connected or node.is_connecting:
            with contextlib.suppress(RuntimeError):
                await node.close()
        elif not node._manager.is_closed:
            await node._manager.close()
        self.remove_node(node)

    async def node_attempt_connection(self, node: sonolink.Node) -> bool:
        """Attempt to connect to a lavalink node and wait for its READY payload."""
        try:
            logger.info("[Sonolink] Attempting to connect to node: %s", node.uri)
            async with asyncio.timeout(4):
                await node.connect()
                await node._ready_event.wait()
            return self.is_node_ready(node)

        except Exception as exc:  # noqa: BLE001 - any node failure must trigger failover
            logger.warning(
                "[Sonolink] Node failed to connect (%s): %s: %s",
                node.uri,
                type(exc).__name__,
                exc,
            )

        self.change_node_score(node.uri, -5)
        return False

    def get_node_score(self, node_uri: str) -> int | None:
        """Get cached score of Lavalink node.

        Parameters
        ----------
        node_uri: str
            URI of the node in the cache.

        Returns
        -------
        int | None
            Node score if node is cached, otherwise ``None``.
        """
        node_entry = self.bot.cached_lavalink_servers.get(node_uri)
        if not node_entry:
            return None
        return node_entry["score"]

    def change_node_ping(self, node_uri: str, ping: int) -> None:
        """Update the ping value for a cached Lavalink node.

        Parameters
        ----------
        node_uri: str
            URI of the node in the cache.
        ping: int
            The new ping value in milliseconds.
        """
        node_entry = self.bot.cached_lavalink_servers.get(node_uri)
        if not node_entry:
            return
        node_entry["ping"] = ping

    def get_node_ping(self, node_uri: str) -> int | None:
        """Get cached ping of Lavalink node.

        Parameters
        ----------
        node_uri: str
            URI of the node in the cache.

        Returns
        -------
        int | None
            Node ping in ms if node is cached, otherwise ``None``.
        """
        node_entry = self.bot.cached_lavalink_servers.get(node_uri)
        if not node_entry:
            return None
        return node_entry["ping"]

    def set_track_exception_probe(
        self,
        guild_id: int,
        track: sonolink.models.Playable | None,
        failed_event: asyncio.Event,
    ) -> None:
        """Store temporary probe entry for node-switch validation.

        Parameters
        ----------
        guild_id: int
            Guild ID the probe belongs to.
        track: :class:`sonolink.models.Playable | None
            Track object being validated after switch.
        failed_event: :class:`asyncio.Event`
            Event set by listeners when track fails on new node.
        """
        self.bot.track_exceptions[guild_id] = (track, failed_event)

    def get_track_exception_probe(
        self, guild_id: int
    ) -> tuple[sonolink.models.Playable | None, asyncio.Event] | None:
        """Get stored track exception probe for guild.

        Parameters
        ----------
        guild_id: int
            Guild ID to look up.

        Returns
        -------
        tuple[sonolink.models.Playable | None, asyncio.Event] | None
            Probe tuple ``(track, event)`` if present, else ``None``.
        """
        return self.bot.track_exceptions.get(guild_id)

    def clear_track_exception_probe(self, guild_id: int) -> None:
        """Remove stored track exception probe for guild."""
        self.bot.track_exceptions.pop(guild_id, None)

    def build_node(self, uri: str, password: str) -> sonolink.Node:
        """Create a new Lavalink node with default settings.

        Parameters
        ----------
        uri: str
            The URI of the Lavalink node (host:port).
        password: str
            The password for the Lavalink node.

        Returns
        -------
        :class:`sonolink.Node`
            The created Lavalink node instance.
        """
        node = self.bot.sonolink_client.create_node(
            uri=uri,
            password=password,
            retries=2,
            resume_timeout=10,
            auto_reconnect=False,
            inactivity_settings=InactivitySettings(
                timeout=600,
                mode=sonolink.InactivityMode.ALL_BOTS,
            ),
            cache_settings=CacheSettings(enabled=True, max_items=100),
        )
        return node

    async def switch_node(
        self,
        player: KexoPlayer,
        play_after: bool = False,
        send_success_message: bool = True,
        send_failure_message: bool = True,
        search_callback: Callable[[], Awaitable[Any]] | None = None,
        track: sonolink.models.Playable | None = None,
        pre_switch_embed: discord.Embed | None = None,
    ) -> sonolink.Node | None:
        """Attempt to switch to a new node for audio playback or search retry.

        Parameters
        ----------
        player: :class:`sonolink.Player`
            The sonolink Player instance to switch the node for.
        play_after: bool
            Whether to play the current track after switching nodes.
        send_success_message: bool
            Whether to send a success message in the text channel upon successful node switch.
        send_failure_message: bool
            Whether to send a failure message in the text channel if no suitable node is found.
        search_callback: Callable[[], Awaitable[Any]] | None
            When in search_mode, this callback is invoked to verify
            the node can successfully perform a search. If the callback times out or fails
            on all attempts for a node, the next node is tried. If all nodes are exhausted,
            returns None.
        track: :class:`sonolink.models.Playable` | None
            Explicit track to resume/replay on the new node (prevents auto-skip races
            from overwriting ``player.current`` before the switch completes).
        pre_switch_embed: :class:`discord.Embed` | None
            Optional status embed sent after marking the guild as switching so concurrent
            track events on the broken node are suppressed while Discord responds.
        """
        # Ensure guild and guild id exist
        guild_obj = cast(_HasID | None, getattr(player, "guild", None))

        if guild_obj is None:
            raise RuntimeError("Cannot switch nodes for a player without a guild")

        guild_id: int = guild_obj.id
        switching_map = self.bot.node_is_switching
        if switching_map.get(guild_id):
            return

        # Set switching to True synchronously before any awaits so concurrent
        # TrackEnd/TrackStart events on the failing node are ignored.
        switching_map[guild_id] = True
        original_autoplay_mode: sonolink.AutoPlayMode = player.autoplay
        target_track = track or getattr(player, "temp_current", None) or player.current
        track_failures = (
            self._get_track_failures(guild_id, target_track)
            if play_after and not search_callback
            else set()
        )
        excluded_nodes: set[str] = set(track_failures)
        _node: sonolink.Node | None = cast(sonolink.Node | None, player.node)
        if _node:
            excluded_nodes.add(_node.uri)
            if play_after and not search_callback:
                track_failures.add(_node.uri)

        saved_queue: list[sonolink.models.Playable] | None = None
        should_skip_unplayable = False

        def _has_human_listeners() -> bool:
            channel = getattr(player, "channel", None)
            members = getattr(channel, "members", None)
            if members is None:
                return True
            return any(not getattr(m, "bot", False) for m in members)

        def _resume_track() -> sonolink.models.Playable | None:
            return (
                target_track or getattr(player, "temp_current", None) or player.current
            )

        def _restore_autoskipped_track(
            expected_track: sonolink.models.Playable,
        ) -> None:
            """Put back a queued track popped by TrackEndEvent(LOAD_FAILED) during switch."""
            current = player.current
            if current is None or is_same_track(current, expected_track):
                return
            if not getattr(current, "autoplay", False):
                player.queue.put_at(0, current)
            player.queue.current_track = None

        def _restore_saved_queue() -> None:
            """Restore the saved user queue if a failed probe cascaded skips."""
            if saved_queue is None:
                return
            if list(player.queue) != saved_queue:
                player.queue.clear()
                if saved_queue:
                    player.queue.put(saved_queue)

        async def _destroy_old_player(target_node: sonolink.Node) -> None:
            """Release the Discord voice session on the old node before migrating."""
            old_node = cast(sonolink.Node | None, getattr(player, "node", None))
            if old_node is None or old_node is target_node:
                return
            session_id = getattr(old_node, "_resume_session", None)
            if not isinstance(session_id, str):
                return
            with contextlib.suppress(Exception):
                await old_node._manager.destroy_player(
                    session_id=session_id,
                    guild_id=str(guild_id),
                )
                await asyncio.sleep(0.1)

        async def _try_move_and_resume(target_node: sonolink.Node) -> bool:
            try:
                # Stop the inactivity timer on previous node to prevent it from disconnecting
                stop_timer = getattr(player, "_stop_inactivity_timer", None)
                if callable(stop_timer):
                    stop_timer()

                resume = _resume_track()
                if play_after and resume is not None:
                    _restore_saved_queue()
                    _restore_autoskipped_track(resume)
                    # Clear current_track before move_to so move_to only migrates voice
                    # state and does not send a duplicate track payload before play().
                    player.queue.current_track = None

                # Destroy the player on the old node BEFORE move_to so two nodes do not
                # fight over the same Discord voice session (avoids 4006 without triggering 4014).
                await _destroy_old_player(target_node)
                await player.move_to(target_node)

                if play_after and resume is not None:
                    player.temp_current = resume
                    await player.play(resume, start=0)

                # Check for inactivity after moving to the new node
                check_inactivity = getattr(player, "_check_inactivity", None)
                if callable(check_inactivity):
                    check_inactivity()
                return True
            except Exception as exc:  # noqa: BLE001 - node handoff failures are recoverable
                logger.warning(
                    "[Sonolink] Failed to move player to %s: %s: %s",
                    target_node.uri,
                    type(exc).__name__,
                    exc,
                )
                self.change_node_score(target_node.uri, -5)
                return False

        async def _try_move_and_search(target_node: sonolink.Node) -> bool:
            """Move player and test the search callback once."""
            try:
                await player.move_to(target_node)
            except Exception as exc:  # noqa: BLE001 - node handoff failures are recoverable
                logger.warning(
                    "[Sonolink] Failed to move player to %s: %s",
                    target_node.uri,
                    exc,
                )
                self.change_node_score(target_node.uri, -5)
                return False

            if not search_callback:
                return True

            try:
                await asyncio.wait_for(search_callback(), timeout=5)
                return True
            except Exception as exc:  # noqa: BLE001 - failed probes mark node unhealthy
                logger.warning(
                    "[Sonolink] Playback probe failed on %s: %s",
                    target_node.uri,
                    exc,
                )
                self.change_node_score(target_node.uri, -5)
                return False

        async def _playback_probe_failed(target_node: sonolink.Node) -> bool:
            # Test only if we were playing something before
            track = _resume_track()
            if not track:
                return False

            track_failed_event = asyncio.Event()
            self.set_track_exception_probe(guild_id, track, track_failed_event)
            try:
                await asyncio.wait_for(track_failed_event.wait(), timeout=2)
                self.change_node_score(target_node.uri, -5)
                return True
            except TimeoutError:
                return False
            finally:
                self.clear_track_exception_probe(guild_id)

        try:
            if not _has_human_listeners():
                with contextlib.suppress(Exception):
                    await player.disconnect()
                return None

            if play_after and not search_callback and len(track_failures) > 3:
                if send_failure_message:
                    embed = discord.Embed(
                        title="",
                        description=":x: Track is unavailable across nodes, skipping.",
                        color=COLOR_RED,
                    )
                    _skip_channel: discord.abc.Messageable = cast(
                        discord.abc.Messageable, player.text_channel
                    )
                    with contextlib.suppress(discord.HTTPException):
                        await _skip_channel.send(embed=embed)
                should_skip_unplayable = True
                return None

            if pre_switch_embed is not None:
                _notice_channel: discord.abc.Messageable = cast(
                    discord.abc.Messageable, player.text_channel
                )
                with contextlib.suppress(discord.HTTPException):
                    await _notice_channel.send(embed=pre_switch_embed)

            if not search_callback:
                if play_after and target_track is not None:
                    # Save any track auto-skipped by TrackEndEvent(LOAD_FAILED) and stop
                    # playback on the failing node so track #2 doesn't play during switch.
                    _restore_autoskipped_track(target_track)
                    saved_queue = list(player.queue)
                    with contextlib.suppress(Exception):
                        await player.stop()

                await player.update(
                    autoplay_settings=AutoPlaySettings(
                        mode=sonolink.AutoPlayMode.DISABLED,
                    )
                )

            max_attempts = min(3, max(1, self.get_available_nodes()))
            for attempt in range(max_attempts):
                if not _has_human_listeners():
                    with contextlib.suppress(Exception):
                        await player.disconnect()
                    return None

                node: sonolink.Node | None = await self.bot.connect_node(
                    exclude_nodes=excluded_nodes
                )
                if not node:
                    break
                excluded_nodes.add(node.uri)

                if search_callback:
                    is_working = await _try_move_and_search(node)
                else:
                    is_working = await _try_move_and_resume(node)
                    if is_working and await _playback_probe_failed(node):
                        is_working = False

                if not is_working:
                    if play_after and not search_callback:
                        track_failures.add(node.uri)
                    continue

                logger.info("[Sonolink] %s. Node switched (%s)", attempt + 1, node.uri)
                if send_success_message:
                    embed = discord.Embed(
                        title="",
                        description=f"**:white_check_mark: Successfully connected to `{node.uri}`**",
                        color=COLOR_GREEN,
                    )
                    _success_channel: discord.abc.Messageable = cast(
                        discord.abc.Messageable, player.text_channel
                    )
                    await _success_channel.send(embed=embed)

                return node

            if send_failure_message:
                embed = discord.Embed(
                    title="",
                    description=":x: Failed to find node to play requested track.",
                    color=COLOR_RED,
                )
                _failure_channel: discord.abc.Messageable = cast(
                    discord.abc.Messageable, player.text_channel
                )
                await _failure_channel.send(embed=embed)
                return None
        finally:
            if not search_callback:
                with contextlib.suppress(Exception):
                    await player.update(
                        autoplay_settings=AutoPlaySettings(
                            mode=original_autoplay_mode,
                        )
                    )
            switching_map[guild_id] = False
            if not _has_human_listeners():
                with contextlib.suppress(Exception):
                    await player.disconnect()
            elif should_skip_unplayable:
                with contextlib.suppress(Exception):
                    await player.skip()
