"""Scraping and content-monitoring configuration."""

############################# Online-Fix ############################
SITE_URL_ONLINEFIX = "https://online-fix.me/"
ICON_ONLINEFIX = "https://online-fix.me/apple-touch-icon.png"

############################# AlienwareArena ############################
ALIENWAREARENA_MAX_RESULTS = 3
SITE_URL_ALIENWAREARENA = (
    "https://eu.alienwarearena.com/esi/featured-tile-data/Giveaway"
)
ALIENWAREARENA_TO_REMOVE = ("Key", "Giveaway", "Steam Game")

############################# Joke APIs ############################
API_JOKEAPI = "https://v2.jokeapi.dev/joke/Miscellaneous,Dark?amount=10"
API_HUMORAPI = "https://api.humorapi.com/jokes/search?number=10&include-tags="
API_DAD_JOKE = "https://icanhazdadjoke.com/search?limit=10"

############################# Lavalink ############################
API_LAVALIST = "https://lavalink-list.ajieblogs.eu.org/All"
