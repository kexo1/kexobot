from __future__ import annotations

import contextlib
import datetime
import logging
import re
from dataclasses import dataclass
from typing import Any

import discord
import httpx
from bs4 import BeautifulSoup, Tag

from app.config.mongo import DB_CACHE, DB_LISTS
from app.config.scraping import (
    ALIENWAREARENA_MAX_RESULTS,
    ALIENWAREARENA_TO_REMOVE,
    ICON_ONLINEFIX,
    SITE_URL_ALIENWAREARENA,
    SITE_URL_ONLINEFIX,
)
from app.data.bot_data import BotConfigManager
from app.utils import make_http_request, strip_text

logger = logging.getLogger(__name__)

_TITLE_SUFFIX_RE = re.compile(r"\s+(?:по сети|online)$", re.IGNORECASE)
_VERSION_RE = re.compile(
    r"(?:до версии|верси[ия]|version|build)\s+v?([0-9][0-9A-Za-z._-]*)",
    re.IGNORECASE,
)
_GOOGLE_TRANSLATE_URL = "https://translate.googleapis.com/translate_a/single"
_CACHE_LIMIT = 50


@dataclass(frozen=True, slots=True)
class OnlineFixArticle:
    title: str
    url: str
    edit_text: str
    thumbnail: str | None
    published_at: datetime.datetime | None
    views: int | None

    @property
    def cache_key(self) -> str:
        return f"{self.url}|{self.edit_text}" if self.edit_text else self.url


def _normalize_game_name(name: str) -> str:
    return name.replace("'", "").strip().lower()


def _parse_article(article: Tag) -> OnlineFixArticle | None:
    if article.find("div", class_="fixed") is not None:
        return None

    link = article.find("a", class_="big-link")
    title_el = article.find("h2", class_="title")
    if not isinstance(link, Tag) or not isinstance(title_el, Tag):
        return None

    url = link.get("href")
    if not isinstance(url, str):
        return None

    raw_title = " ".join(title_el.get_text().split())
    title = _TITLE_SUFFIX_RE.sub("", raw_title).strip()
    if not title:
        return None

    edit_el = article.find("div", class_="edit")
    edit_text = " ".join(edit_el.get_text().split()) if isinstance(edit_el, Tag) else ""

    thumbnail: str | None = None
    if isinstance(img_el := article.find("img"), Tag):
        src = img_el.get("data-src") or img_el.get("src")
        if isinstance(src, str):
            thumbnail = src

    published_at: datetime.datetime | None = None
    if isinstance(time_el := article.find("time"), Tag):
        dt_str = time_el.get("datetime")
        if isinstance(dt_str, str):
            with contextlib.suppress(ValueError):
                published_at = datetime.datetime.fromisoformat(dt_str)

    views: int | None = None
    if (
        isinstance(eye_el := article.find("i", class_="fa-eye"), Tag)
        and eye_el.next_sibling is not None
        and (match := re.search(r"\d+", str(eye_el.next_sibling)))
    ):
        views = int(match.group(0))

    return OnlineFixArticle(
        title=title,
        url=url,
        edit_text=edit_text,
        thumbnail=thumbnail,
        published_at=published_at,
        views=views,
    )


def parse_onlinefix_articles(html: str) -> list[OnlineFixArticle]:
    """Extract all game articles from Online-Fix's ``#dle-content`` container."""
    soup = BeautifulSoup(html, "html.parser")
    content = soup.find("div", id="dle-content")
    if not isinstance(content, Tag):
        logger.warning("[Online-Fix] dle-content container not found")
        return []

    articles: list[OnlineFixArticle] = []
    for node in content.find_all("article", class_="news"):
        if isinstance(node, Tag) and (parsed := _parse_article(node)) is not None:
            articles.append(parsed)
    return articles


class ContentMonitor:
    """Monitors and posts game updates and free giveaways."""

    def __init__(
        self,
        config_manager: BotConfigManager,
        session: httpx.AsyncClient,
        game_updates_channel: discord.TextChannel,
        free_stuff_channel: discord.TextChannel,
        user_kexo: discord.User | None = None,
    ) -> None:
        self._config_manager = config_manager
        self._session = session
        self._game_updates_channel = game_updates_channel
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

    async def online_fix(self) -> None:
        """Checks for tracked games and updates on the Online-Fix homepage."""
        onlinefix_cache, games = await self._load_onlinefix_cache()
        response = await make_http_request(self._session, SITE_URL_ONLINEFIX)
        if not response:
            return

        tracked = {_normalize_game_name(name) for name in games if name.strip()}
        cached = set(onlinefix_cache)
        changed = False

        for article in parse_onlinefix_articles(response.text):
            if _normalize_game_name(article.title) not in tracked:
                continue
            if article.cache_key in cached:
                continue

            await self._send_onlinefix_embed(article)
            onlinefix_cache.append(article.cache_key)
            cached.add(article.cache_key)
            changed = True

        if changed:
            del onlinefix_cache[:-_CACHE_LIMIT]
            await self._config_manager.save("onlinefix_cache", DB_CACHE)

    async def _send_onlinefix_embed(self, article: OnlineFixArticle) -> None:
        description = ""
        if article.edit_text:
            translated = await self._translate_russian(article.edit_text)
            version_match = _VERSION_RE.search(article.edit_text) or _VERSION_RE.search(
                translated
            )
            if version_match:
                version = version_match.group(1).rstrip(".")
                title = f"{article.title} got updated to v{version}"
            else:
                title = f"{article.title} got updated"
            description = translated.replace(". ", ".\n")
        else:
            title = f"{article.title} got added"

        embed = discord.Embed(
            title=title,
            url=article.url,
            description=description,
            color=discord.Color.blue(),
        )
        footer_parts = ["online-fix.me"]
        if article.published_at is not None:
            footer_parts.append(article.published_at.strftime("%d.%m.%Y %H:%M"))
        if article.views is not None:
            footer_parts.append(f"{article.views:,} views")
        embed.set_footer(text=" • ".join(footer_parts), icon_url=ICON_ONLINEFIX)
        if article.thumbnail:
            embed.set_thumbnail(url=article.thumbnail)

        await self._game_updates_channel.send(embed=embed)

    async def _translate_russian(self, text: str) -> str:
        try:
            response = await self._session.get(
                _GOOGLE_TRANSLATE_URL,
                params={"client": "gtx", "sl": "ru", "tl": "en", "dt": "t", "q": text},
                timeout=10,
            )
            response.raise_for_status()
            data = response.json()
            translated = "".join(
                part[0] for part in data[0] if isinstance(part, list) and part[0]
            )
            return translated or text
        except Exception as exc:  # noqa: BLE001 - fall back to original Russian text
            logger.warning("[Online-Fix] Translation failed: %s", exc)
            return text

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

    async def _load_onlinefix_cache(self) -> tuple[list[str], list[str]]:
        onlinefix_cache: list[str] = await self._config_manager.get(
            "onlinefix_cache", DB_CACHE
        )
        games: list[str] = await self._config_manager.get("games", DB_LISTS)
        return onlinefix_cache, games
