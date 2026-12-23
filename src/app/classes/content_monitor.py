from __future__ import annotations

from typing import Any

import discord
import httpx
from bs4 import BeautifulSoup

from app.config.mongo import DB_CACHE, DB_LISTS
from app.config.scraping import (
    ALIENWAREARENA_MAX_RESULTS,
    ALIENWAREARENA_TO_REMOVE,
    SITE_URL_ALIENWAREARENA,
)
from app.data.bot_data import BotConfigManager
from app.utils import make_http_request, strip_text


class ContentMonitor:
    """Monitors and posts free giveaways."""

    def __init__(
        self,
        config_manager: BotConfigManager,
        session: httpx.AsyncClient,
        free_stuff_channel: discord.TextChannel,
        user_kexo: discord.User | None = None,
    ) -> None:
        self._config_manager = config_manager
        self._session = session
        self._free_stuff_channel = free_stuff_channel
        self._user_kexo = user_kexo

    async def alienware_arena(self) -> None:
        """Checks for free games from Alienware Arena."""
        alienwarearena_cache, to_filter = await self._load_alienware_cache()
        json_data = await make_http_request(
            self._session, SITE_URL_ALIENWAREARENA, get_json=True
        )
        if not json_data:
            return
        await self._send_alienware_arena_embed(
            json_data, alienwarearena_cache, to_filter
        )

    async def _send_alienware_arena_embed(
        self,
        json_data: dict[str, Any],
        alienwarearena_cache: list[str],
        to_filter: list[str],
    ) -> None:
        alienwarearena_cache_copy = alienwarearena_cache.copy()

        for giveaway in json_data["data"][:ALIENWAREARENA_MAX_RESULTS]:
            url = "https://eu.alienwarearena.com" + giveaway["url"]
            if url in alienwarearena_cache_copy:
                break

            title = giveaway["title"]
            if any(k.lower() in title.lower() for k in to_filter):
                continue

            title = strip_text(title, ALIENWAREARENA_TO_REMOVE)
            alienwarearena_cache.pop(0)
            alienwarearena_cache.append(url)

            soup = BeautifulSoup(giveaway["description"], "html.parser")
            paragraphs = soup.find_all("p")
            description = (
                paragraphs[1].get_text(strip=True) if len(paragraphs) > 1 else ""
            )

            embed = discord.Embed(
                title=title,
                description=description,
                colour=discord.Colour.dark_theme(),
                url=url,
            )
            embed.set_image(url=giveaway["image"])
            await self._free_stuff_channel.send(embed=embed)

        if alienwarearena_cache != alienwarearena_cache_copy:
            await self._config_manager.save("alienwarearena_cache", DB_CACHE)

    async def _load_alienware_cache(self) -> tuple[list[str], list[str]]:
        alienwarearena_cache: list[str] = await self._config_manager.get(
            "alienwarearena_cache", DB_CACHE
        )
        to_filter: list[str] = await self._config_manager.get(
            "alienwarearena_exceptions", DB_LISTS
        )
        return alienwarearena_cache, to_filter
