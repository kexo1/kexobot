from __future__ import annotations

import logging
import random
from dataclasses import dataclass
from typing import TYPE_CHECKING

import discord
import httpx
from discord import app_commands
from discord.ext import commands

from app.config.music import API_RADIO_BROWSER_SERVERS, RADIO_BROWSER_USER_AGENT
from app.music.playback import MusicPlaybackService
from app.response_handler import defer_interaction, send

if TYPE_CHECKING:
    from app.client import KexoBotClient

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RadioStation:
    """Normalized radio station entry returned by Radio Browser."""

    name: str
    stream_url: str
    country: str
    country_code: str
    hls: bool
    bitrate: int


def build_station_search_params(
    *,
    station: str = "",
    country: str = "",
    limit: int = 15,
) -> dict[str, str]:
    """Build query parameters for Radio Browser's ``/json/stations/search`` endpoint."""
    params: dict[str, str] = {
        "hidebroken": "true",
        "lastcheckok": "1",
        "limit": str(limit),
    }
    cleaned_station = station.strip()
    if cleaned_station:
        params["name"] = cleaned_station
        params["order"] = "clickcount"
        params["reverse"] = "true"
    else:
        params["order"] = "random"

    cleaned_country = country.strip()
    if cleaned_country:
        if len(cleaned_country) == 2 and cleaned_country.isalpha():
            params["countrycode"] = cleaned_country.upper()
        else:
            params["country"] = cleaned_country.title()

    return params


def parse_radio_stations(payload: object) -> list[RadioStation]:
    """Parse raw Radio Browser JSON into valid ``RadioStation`` objects."""
    if not isinstance(payload, list):
        return []

    stations: list[RadioStation] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        raw_url = item.get("url_resolved") or item.get("url")
        if not isinstance(raw_url, str):
            continue
        stream_url = raw_url.strip()
        if not stream_url.startswith(("http://", "https://")):
            continue

        raw_name = item.get("name")
        name = (
            raw_name.strip()
            if isinstance(raw_name, str) and raw_name.strip()
            else stream_url
        )
        raw_country = item.get("country")
        country = raw_country.strip() if isinstance(raw_country, str) else ""
        raw_code = item.get("countrycode")
        country_code = raw_code.strip().upper() if isinstance(raw_code, str) else ""
        raw_hls = item.get("hls")
        hls = bool(raw_hls) if isinstance(raw_hls, (bool, int)) else False
        raw_bitrate = item.get("bitrate")
        bitrate = raw_bitrate if isinstance(raw_bitrate, int) else 0

        stations.append(
            RadioStation(
                name=name,
                stream_url=stream_url,
                country=country,
                country_code=country_code,
                hls=hls,
                bitrate=bitrate,
            )
        )
    return stations


def select_best_station(
    stations: list[RadioStation],
    *,
    country_filter: str = "",
    pick_random: bool = False,
) -> RadioStation | None:
    """Pick the best Lavalink-friendly station (preferring non-HLS streams)."""
    candidates = stations
    cleaned_country = country_filter.strip().lower()
    if cleaned_country:
        candidates = [
            s
            for s in stations
            if cleaned_country in s.country.lower()
            or cleaned_country == s.country_code.lower()
        ]

    if not candidates:
        return None

    direct_streams = [s for s in candidates if not s.hls]
    pool = direct_streams or candidates
    return random.choice(pool) if pick_random else pool[0]


class RadioCommands(commands.Cog):
    """Commands for finding and playing internet radio stations via Radio Browser."""

    def __init__(self, bot: KexoBotClient) -> None:
        self._bot = bot
        self._session = bot.session
        self._playback = MusicPlaybackService(bot)

    radio = app_commands.Group(name="radio", description="All radio commands")

    @radio.command(name="random", description="Plays a random live radio station.")
    @app_commands.describe(
        country="Optional country name or 2-letter code (e.g. Slovakia, SK, Japan).",
        play_next="If enabled, inserts the station at the top of queue.",
    )
    @app_commands.checks.cooldown(1, 4, key=lambda i: i.user.id)
    @app_commands.guild_only()
    async def radio_random(
        self,
        ctx: discord.Interaction,
        country: str = "",
        play_next: bool = False,
    ) -> None:
        """Pick a random working radio station from Radio Browser and play it."""
        await defer_interaction(ctx)

        params = build_station_search_params(country=country, limit=15)
        stations = await self._search_stations(params)
        if stations is None:
            await send(ctx, code="RADIO_ERROR")
            return

        chosen = select_best_station(stations, pick_random=True)
        if chosen is None:
            if country.strip():
                await send(ctx, code="RADIO_NO_STATION_FOUND", search=country.strip())
            else:
                await send(ctx, code="RADIO_ERROR")
            return

        await self._playback.execute_play(ctx, chosen.stream_url, play_next)

    @radio.command(name="play", description="Search and play a live radio station.")
    @app_commands.describe(
        station="Radio station name to search for.",
        country="Optional country name or 2-letter code (e.g. Slovakia, SK, GB).",
        play_next="If enabled, inserts the station at the top of queue.",
    )
    @app_commands.checks.cooldown(1, 4, key=lambda i: i.user.id)
    @app_commands.guild_only()
    async def play_radio(
        self,
        ctx: discord.Interaction,
        station: str,
        country: str = "",
        play_next: bool = False,
    ) -> None:
        """Search and play a radio station via Radio Browser."""
        await defer_interaction(ctx)

        params = build_station_search_params(station=station, country=country, limit=15)
        stations = await self._search_stations(params)
        if stations is None:
            await send(ctx, code="RADIO_ERROR")
            return

        chosen = select_best_station(stations)

        # Fallback: Radio Browser's `country` parameter is case-sensitive, so if a
        # multi-word country name missed (e.g. "United States of America"), retry
        # without the server-side country filter and match client-side.
        cleaned_country = country.strip()
        if chosen is None and cleaned_country and len(cleaned_country) > 2:
            fallback_params = build_station_search_params(station=station, limit=50)
            fallback_stations = await self._search_stations(fallback_params)
            if fallback_stations is None:
                await send(ctx, code="RADIO_ERROR")
                return
            chosen = select_best_station(
                fallback_stations, country_filter=cleaned_country
            )

        if chosen is None:
            await send(ctx, code="RADIO_NO_STATION_FOUND", search=station)
            return

        await self._playback.execute_play(ctx, chosen.stream_url, play_next)

    async def _search_stations(
        self, params: dict[str, str]
    ) -> list[RadioStation] | None:
        """Query Radio Browser mirrors in random order until one succeeds."""
        servers = list(API_RADIO_BROWSER_SERVERS)
        random.shuffle(servers)
        headers = {
            "User-Agent": RADIO_BROWSER_USER_AGENT,
            "Accept": "application/json",
        }

        for base_url in servers:
            url = f"{base_url}/json/stations/search"
            try:
                response = await self._session.get(
                    url,
                    params=params,
                    headers=headers,
                    timeout=5.0,
                )
                response.raise_for_status()
                return parse_radio_stations(response.json())
            except httpx.HTTPError, ValueError:
                logger.warning("[Radio] Radio Browser mirror failed: %s", base_url)

        return None


async def setup(bot: KexoBotClient) -> None:
    cog = RadioCommands(bot)
    await bot.add_cog(cog)
    bot.tree.add_command(cog.radio, override=True)
