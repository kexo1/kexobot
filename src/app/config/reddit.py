"""Reddit API credentials and subreddit configuration."""

import os
from typing import TypedDict

############################# Reddit Configuration ############################
ENV_REDDIT_CLIENT_ID = os.getenv("REDDIT_CLIENT_ID")
ENV_REDDIT_SECRET = os.getenv("REDDIT_SECRET")
ENV_REDDIT_USER_AGENT = os.getenv("REDDIT_USER_AGENT")
ENV_REDDIT_USERNAME = os.getenv("REDDIT_USERNAME")
ENV_REDDIT_PASSWORD = os.getenv("REDDIT_PASSWORD")

############################# Icons ############################
ICON_REDDIT = (
    "https://www.redditstatic.com/desktop2x/img/favicon/apple-icon-180x180.png"
)

############################# Subreddits ############################
SHITPOST_SUBREDDITS_DEFAULT = (
    "discordVideos",
    "okbuddyretard",
    "shitposting",
    "MemeVideos",
)

SHITPOST_SUBREDDITS_ALL = (
    "discordVideos",
    "okbuddyretard",
    "MemeVideos",
    "dankvideos",
    "whenthe",
    "ihaveihaveihavereddit",
    "memes",
    "simpsonsshitposting",
    "shitposting",
    "clamworks",
)

############################# Scraping ############################
REDDIT_TO_REMOVE = (" *", "* ", "*", "---")
REDDIT_FREEGAMEFINDINGS_MAX_RESULTS = 5
REDDIT_CRACKWATCH_MAX_RESULTS = 5
CRACKWATCH_HIGHLIGHT_KEYWORDS = ["denuvo removed", "voices38"]


############################# Default Embeds ############################
class FreeGameEmbed(TypedDict):
    title: str
    description: str
    icon: str


REDDIT_FREEGAMEFINDINGS_EMBEDS: dict[str, FreeGameEmbed] = {
    "Default": {
        "title": "",
        "description": "",
        "icon": "",
    },
    "AlienwareArena": {
        "title": "AlienwareArena",
        "description": "**AlienwareArena** - "
        "keys from this site __disappear really fast__ so you should get it fast!",
        "icon": "https://play-lh.googleusercontent.com"
        "/X3K4HfYdxmascX5mRFikhuv8w8BYvg1Ny_R4ndNhF1C7GgjPeIKfROvbcOcjhafFmLdl",
    },
    "Fanatical": {
        "title": "Fanatical",
        "description": "**Fanatical** - keys from this site __disappear really fast__ so you should get it fast!",
        "icon": "https://files.catbox.moe/6hns7j.png",
    },
}
