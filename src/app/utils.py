import asyncio
import html
import json
import logging
import time
from typing import Any, Literal, cast, overload

import asyncpraw.models
import asyncprawcore.exceptions
import discord
import httpx
import sonolink
import sonolink.models as sl_models

from app.config.colors import COLOR_GREEN
from app.config.discord import ICON_YOUTUBE
from app.config.music import MUSIC_TO_REMOVE
from app.config.reddit import ICON_REDDIT

logger = logging.getLogger(__name__)


async def get_subreddit_icon(
    subreddit: asyncpraw.models.Subreddit,
    cache: dict[str, str],
) -> str:
    """Return a subreddit's icon URL from memory cache or Reddit API."""
    key = subreddit.display_name.lower()
    if key in cache:
        return cache[key]

    icon = ""
    try:
        await subreddit.load()
        icon = html.unescape(
            str(getattr(subreddit, "community_icon", "") or subreddit.icon_img or "")
        )
    except asyncprawcore.exceptions.AsyncPrawcoreException as exc:
        logger.warning(
            "[Reddit] Failed to load icon for r/%s: %s",
            subreddit.display_name,
            exc,
        )

    if icon:
        cache[key] = icon
    return icon or ICON_REDDIT


def load_text_file(name: str) -> list[str]:
    """Load a text file and return its content as lines.

    Parameters
    ----------
    name: str
        The name of the text file to load (without the .txt extension).
    """
    with open(f"text-files/{name}.txt", encoding="utf8") as f:
        return f.read().splitlines()


async def get_url_response_time(session: httpx.AsyncClient, url: str) -> int:
    """Get the response time of a URL in milliseconds.

    Parameters
    ----------
    session: :class:`httpx.AsyncClient`
        The HTTP client to use for the request.
    url: str
        The URL to check the response time of.

    Returns
    -------
    int
        The response time of the URL in milliseconds, or 9999 if the request failed.
    """
    try:
        start_time = time.perf_counter()
        await session.get(url, timeout=5)
        return int((time.perf_counter() - start_time) * 1000)
    except httpx.RequestError:
        return 9999


def strip_text(text: str, to_strip: tuple[str, ...]) -> str:
    """Strip unwanted characters from a string.

    Parameters
    ----------
    text: str
        The string to strip.
    to_strip: tuple
        The characters to strip from the string.

    Returns
    -------
    str
        The stripped string.
    """
    for char in to_strip:
        text = text.replace(char, "")
    return text.strip()


def is_same_track(
    track: sl_models.Playable | None, payload_track: sl_models.Playable | None
) -> bool:
    """Return True when two Playable objects represent the same encoded track."""
    if track is None or payload_track is None:
        return False
    track_encoded = getattr(track, "encoded", None)
    payload_encoded = getattr(payload_track, "encoded", None)
    return bool(
        track == payload_track
        or (track_encoded and payload_encoded and track_encoded == payload_encoded)
    )


def format_exception_summary(message: str | None, max_length: int = 128) -> str:
    """Extract a concise single-line summary from a Lavalink exception message."""
    if not message:
        return "Unknown error"
    for line in message.splitlines():
        cleaned = line.strip()
        if cleaned:
            if len(cleaned) <= max_length:
                return cleaned
            return cleaned[: max_length - 1].rstrip() + "…"
    return "Unknown error"


def fix_audio_title(track: sl_models.Playable) -> str:
    """Fix the title of an audio track by removing unwanted characters.

    Parameters
    ----------
    track: :class:`sonolink.Playable`
        The audio track to fix.

    Returns
    -------
    str
        The fixed title of the audio track.
    """
    if track.title and track.title != "Unknown title":
        title = track.title
    else:
        title = cast(str, track.uri)  # a loaded Playable always has a uri

    for char in MUSIC_TO_REMOVE:
        title = title.replace(char, "")
    return title.replace("[", r"\[").replace("]", r"\]").strip()


def get_track_requester_name(track: sl_models.Playable) -> str:
    """Get the requester name from a track's extras.

    Parameters
    ----------
    track: :class:`sonolink.Playable`
        The track to get the requester name from.

    Returns
    -------
    str
        The requester name, or ``"Unknown"`` if not set.
    """
    return getattr(track.extras, "requester_name", "Unknown")


def get_track_requester_avatar(track: sl_models.Playable) -> str | None:
    """Get the requester avatar URL from a track's extras.

    Parameters
    ----------
    track: :class:`sonolink.Playable`
        The track to get the requester avatar from.

    Returns
    -------
    str | None
        The requester avatar URL, or ``None`` if not set.
    """
    return getattr(track.extras, "requester_avatar", None)


def make_now_playing_embed(track: sl_models.Playable) -> discord.Embed:
    """Create a 'Now playing' embed for a given track.

    Parameters
    ----------
    track: :class:`sonolink.Playable`
        The track to create the embed for.

    Returns
    -------
    :class:`discord.Embed`
        The embed to send.
    """
    embed = discord.Embed(
        color=COLOR_GREEN,
        title="Now playing",
        description=f"[**{fix_audio_title(track)}**]({track.uri})",
    )

    requester_name = get_track_requester_name(track)
    requester_avatar = get_track_requester_avatar(track)

    if not track.autoplay:
        embed.set_footer(
            text=f"Requested by {requester_name}",
            icon_url=requester_avatar,
        )
    else:
        embed.set_footer(
            text="YouTube Autoplay",
            icon_url=ICON_YOUTUBE,
        )

    embed.set_thumbnail(url=track.artwork)
    return embed


def find_track(player: sonolink.Player, to_find: str) -> int | None:
    """Find a track in the player's queue by title or index.

    Parameters
    ----------
    player: :class:`sonolink.Player`
        The sonolink Player instance.
    to_find: str
        The title or index of the track to find.

    Returns
    -------
    int | None
        The index of the track in the queue if found, None otherwise.
    """
    if not to_find.isdigit():
        for i, track in enumerate(player.queue):
            if to_find.lower() in track.title.lower():
                return i + 1

            if i != len(player.queue) - 1:
                continue

            return None
    else:
        index = int(to_find)
        if index > len(player.queue):
            return None

        return index


@overload
async def make_http_request(
    session: httpx.AsyncClient,
    url: str,
    data: dict[str, Any] | str | None = ...,
    headers: dict[str, Any] | None = ...,
    retries: int = ...,
    timeout: float = ...,
    *,
    get_json: Literal[True],
    binary: bool = ...,
) -> Any | None: ...  # parsed JSON: object or array


@overload
async def make_http_request(
    session: httpx.AsyncClient,
    url: str,
    data: dict[str, Any] | str | None = ...,
    headers: dict[str, Any] | None = ...,
    retries: int = ...,
    timeout: float = ...,
    get_json: Literal[False] = ...,
    binary: bool = ...,
) -> httpx.Response | None: ...


async def make_http_request(
    session: httpx.AsyncClient,
    url: str,
    data: dict[str, Any] | str | None = None,
    headers: dict[str, Any] | None = None,
    retries: int = 2,
    timeout: float = 3.0,
    get_json: bool = False,
    binary: bool = False,
) -> httpx.Response | dict[str, Any] | None:
    """
    Make an HTTP request with retry logic.

    Parameters
    ----------
    session: :class:`httpx.AsyncClient`
        The httpx client session to use for the request.
    url: str
        The URL to make the request to.
    data: dict | None
        The data to send with the request (for POST requests).
    headers: dict | None
        The headers to include with the request.
    retries: int
        The number of times to retry the request on failure.
    timeout: float
        The timeout for the request in seconds.
    get_json: bool
        Whether to return the response as JSON.
    binary: bool
        Whether to treat the response as binary content (e.g., MP3 files).

    Returns
    -------
    :class:`httpx.Response` | dict | list | None
        The response object (or parsed JSON) from the request, or None if the request failed.
    """
    for attempt in range(retries):
        try:
            if isinstance(data, str):
                response = await session.post(
                    url, content=data, headers=headers, timeout=timeout
                )
            elif data:
                response = await session.post(
                    url, data=data, headers=headers, timeout=timeout
                )
            else:
                response = await session.get(url, headers=headers, timeout=timeout)

            # Don't raise for status for MP3 files or binary content
            if not (url.endswith(".mp3") or binary):
                response.raise_for_status()

            if get_json:
                return cast(dict[str, Any], response.json())
            return response
        except (
            httpx.ReadTimeout,
            httpx.TimeoutException,
            httpx.ConnectError,
            httpx.HTTPError,
        ) as e:
            if attempt == retries - 1:
                logger.warning("[Httpx] Request failed (%s): %s", type(e).__name__, url)
                return None
            await asyncio.sleep(1 * (attempt + 1))
        except json.decoder.JSONDecodeError:
            logger.warning("[Httpx] Failed to decode JSON: %s", url)
    return None


class EmbedPaginator(discord.ui.View):
    """A paginator for displaying embeds that are too long for Discord.

    This view creates two buttons, "Previous" and "Next",
    that allow the user to navigate through the pages of embeds.

    Parameters
    ----------
    embeds : list[discord.Embed]
        A list of embeds to be displayed in the paginator.
    timeout : int
        The time in seconds before the paginator times out. Default is 600 seconds.
    """

    _embeds: list[discord.Embed]
    _current_page: int

    def __init__(self, embeds: list[discord.Embed], timeout: int = 600) -> None:
        super().__init__(timeout=timeout)
        self._embeds = embeds
        self._current_page = 0

    async def update_message(self, interaction: discord.Interaction) -> None:
        """Updates the message with the current embed.

        Parameters
        ----------
        interaction: :class:`discord.Interaction`
            The interaction that triggered the button click.
        """
        await interaction.response.edit_message(
            embed=self._embeds[self._current_page], view=self
        )

    @discord.ui.button(label="Previous", style=discord.ButtonStyle.blurple)
    async def previous(
        self, interaction: discord.Interaction, _button: discord.ui.Button[Any]
    ) -> None:
        """Handles the "Previous" button click event.

        Parameters
        ----------
        button: :class:`discord.ui.Button`
            The button that was clicked.
        interaction: :class:`discord.Interaction`
            The interaction that triggered the button click.
        """
        if self._current_page > 0:
            self._current_page -= 1
        else:
            self._current_page = len(self._embeds) - 1
        await self.update_message(interaction)

    @discord.ui.button(label="Next", style=discord.ButtonStyle.blurple)
    async def next(
        self, interaction: discord.Interaction, _button: discord.ui.Button[Any]
    ) -> None:
        """Handles the "Next" button click event.

        Parameters
        ----------
        button: :class:`discord.ui.Button`
            The button that was clicked.
        interaction: :class:`discord.Interaction`
            The interaction that triggered the button click.
        """
        if self._current_page < len(self._embeds) - 1:
            self._current_page += 1
        else:
            self._current_page = 0
        await self.update_message(interaction)
