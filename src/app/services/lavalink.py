from __future__ import annotations

import asyncio
import copy
import logging
from collections.abc import Collection
from urllib.parse import urlparse

import httpx
import sonolink

from app.client import KexoBotClient
from app.config.mongo import DB_CACHE
from app.config.music import LAVALINK_URL
from app.data.bot_data import NodeCacheEntry
from app.utils import get_url_response_time

MAX_CANDIDATES = 8
STANDBY_NODE_TARGET = 3
logger = logging.getLogger(__name__)


def _excluded_hosts(uris: Collection[str] | None) -> set[str]:
    hosts: set[str] = set()
    for uri in uris or ():
        host = urlparse(uri).hostname
        if host:
            hosts.add(host.lower())
    return hosts


def _is_excluded_uri(
    uri: str,
    excluded_uris: set[str],
    excluded_hosts: set[str],
) -> bool:
    if uri in excluded_uris:
        return True
    host = urlparse(uri).hostname
    return bool(host and host.lower() in excluded_hosts)


class LavalinkNodeService:
    """Manage Lavalink node connections, standby pool, cached scores, and health checks."""

    def __init__(self, bot: KexoBotClient) -> None:
        self._bot = bot
        self._standby_task: asyncio.Task[None] | None = None

    def _prioritize_candidates(
        self,
        exclude_nodes: Collection[str] | None = None,
    ) -> list[tuple[str, NodeCacheEntry]]:
        excluded_uris = set(exclude_nodes or ())
        excluded_hosts = _excluded_hosts(excluded_uris)
        node_candidates = copy.deepcopy(self._bot.cached_lavalink_servers)

        for uri in list(node_candidates):
            if _is_excluded_uri(uri, excluded_uris, excluded_hosts):
                node_candidates.pop(uri, None)
        return sorted(
            node_candidates.items(),
            key=lambda item: (item[0] == LAVALINK_URL, item[1]["score"]),
            reverse=True,
        )

    def _pick_ready_standby(
        self,
        exclude_nodes: Collection[str] | None = None,
    ) -> sonolink.Node | None:
        """Return the highest-scored already-connected ready node, if any."""
        excluded_uris = set(exclude_nodes or ())
        excluded_hosts = _excluded_hosts(excluded_uris)

        ready_nodes = [
            candidate
            for candidate in self._bot.sonolink_client.nodes
            if not _is_excluded_uri(candidate.uri, excluded_uris, excluded_hosts)
            and self._bot.state.is_node_ready(candidate)
        ]
        if not ready_nodes:
            return None

        ready_nodes.sort(
            key=lambda n: (
                n.uri == LAVALINK_URL,
                self._bot.state.get_node_score(n.uri) or 0,
            ),
            reverse=True,
        )
        return ready_nodes[0]

    async def connect_node(
        self,
        exclude_nodes: list[str] | set[str] | None = None,
    ) -> sonolink.Node | None:
        """Connect to a cached node, preferring ready standby nodes and higher scores.

        When ``exclude_nodes`` is passed as a ``set[str]``, any node URI that fails
        to connect is added to it so callers (such as ``switch_node``) do not retry
        the same dead node on subsequent attempts.
        """
        async with self._bot.connect_node_lock:
            standby = self._pick_ready_standby(exclude_nodes)
            if standby is not None:
                self._bot.node = standby
                logger.info("[Sonolink] Using ready standby node: %s", standby.uri)
                return standby

            node: sonolink.Node | None = None
            is_connected = False
            prioritized_nodes = self._prioritize_candidates(exclude_nodes)[
                :MAX_CANDIDATES
            ]

            for node_uri, node_info in prioritized_nodes:
                existing_node = next(
                    (
                        candidate
                        for candidate in self._bot.sonolink_client.nodes
                        if candidate.uri == node_uri
                    ),
                    None,
                )

                if existing_node is not None and self._bot.state.is_node_ready(
                    existing_node
                ):
                    node = existing_node
                    is_connected = True
                else:
                    if existing_node is not None:
                        await self._bot.state.close_and_remove_node(existing_node)

                    node = self._bot.state.build_node(
                        node_uri,
                        str(node_info["password"]),
                    )
                    is_connected = await self._bot.state.node_attempt_connection(node)
                    if not is_connected:
                        await self._bot.state.close_and_remove_node(node)
                        if isinstance(exclude_nodes, set):
                            exclude_nodes.add(node_uri)
                        node = None

                if is_connected:
                    break

            await self.upload_cached_servers()

            if not is_connected or node is None:
                if not self._bot.state.is_node_ready(self._bot.node):
                    self._bot.node = None
                logger.critical("[Lavalink] No lavalink servers available.")
                return None

            self._bot.node = node

        return node

    async def ensure_standby_nodes(
        self,
        exclude_nodes: Collection[str] | None = None,
    ) -> None:
        """Keep up to ``STANDBY_NODE_TARGET`` ready nodes connected for instant failover."""
        async with self._bot.connect_node_lock:
            ready_uris = {
                n.uri
                for n in self._bot.sonolink_client.nodes
                if self._bot.state.is_node_ready(n)
            }
            if len(ready_uris) >= STANDBY_NODE_TARGET:
                return

            excluded = ready_uris | set(exclude_nodes or ())
            # Deduplicate candidates by hostname so two ports of the same server
            # (e.g. :443 and :9018) do not consume multiple standby slots.
            seen_hosts = _excluded_hosts(excluded)
            candidates: list[tuple[str, NodeCacheEntry]] = []
            for uri, info in self._prioritize_candidates(excluded):
                host = urlparse(uri).hostname
                host_key = host.lower() if host else uri
                if host_key in seen_hosts:
                    continue
                seen_hosts.add(host_key)
                candidates.append((uri, info))
                if len(candidates) >= MAX_CANDIDATES:
                    break
            if not candidates:
                return

            async def _connect_one(uri: str, password: str) -> bool:
                existing = next(
                    (n for n in self._bot.sonolink_client.nodes if n.uri == uri),
                    None,
                )
                if existing is not None:
                    if self._bot.state.is_node_ready(existing):
                        return True
                    await self._bot.state.close_and_remove_node(existing)

                candidate = self._bot.state.build_node(uri, password)
                ok = await self._bot.state.node_attempt_connection(candidate)
                if not ok:
                    await self._bot.state.close_and_remove_node(candidate)
                return ok

            # Connect in small parallel batches until we reach STANDBY_NODE_TARGET
            # so dead nodes at the top of the list don't leave the standby pool empty.
            index = 0
            while len(ready_uris) < STANDBY_NODE_TARGET and index < len(candidates):
                needed = STANDBY_NODE_TARGET - len(ready_uris)
                batch = candidates[index : index + needed]
                index += len(batch)
                results = await asyncio.gather(
                    *(_connect_one(uri, str(info["password"])) for uri, info in batch)
                )
                for (uri, _), ok in zip(batch, results, strict=True):
                    if ok:
                        ready_uris.add(uri)

            await self.upload_cached_servers()

    def schedule_standby_warmup(
        self,
        exclude_nodes: Collection[str] | None = None,
    ) -> None:
        """Warm up standby nodes in the background if a warmup isn't already running."""
        if self._standby_task is not None and not self._standby_task.done():
            return

        def _log_task_error(task: asyncio.Task[None]) -> None:
            if not task.cancelled() and (exc := task.exception()) is not None:
                logger.warning("[Sonolink] Standby node warmup failed: %s", exc)

        self._standby_task = asyncio.create_task(
            self.ensure_standby_nodes(exclude_nodes=exclude_nodes)
        )
        self._standby_task.add_done_callback(_log_task_error)

    async def upload_cached_servers(self) -> None:
        """Persist the cached Lavalink server scores and ping data."""
        await self._bot.config_manager.save("lavalink_servers", DB_CACHE)

    async def test_all_node_pings(self, session: httpx.AsyncClient) -> None:
        """Refresh cached node ping measurements and persist the results."""
        uris = list(self._bot.cached_lavalink_servers)

        async def ping_one(uri: str) -> None:
            ping = await get_url_response_time(session, uri)
            self._bot.state.change_node_ping(uri, ping)

        await asyncio.gather(*(ping_one(uri) for uri in uris))
        await self.upload_cached_servers()
        logger.info("[Lavalink] Daily ping test completed and saved to database.")
