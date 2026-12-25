<div align="center">

[![Python Badge]][Python]
[![MongoDB Badge]][MongoDB]
[![Docker Badge]][Docker]

# KexoBOT

</div>

Discord Python bot used for:

- **Automation** — Manages a MongoDB database, fetches Superfighters Deluxe server status, and scrapes game updates/giveaways from Reddit and Alienware Arena
- **Music** — Uses `sonolink` with a bundled Lavalink v4 node (and public Lavalink fallback) to play YouTube, SoundCloud, and radio streams
- **Fun** — Includes commands for trolling friends, jokes, and pulling memes from Reddit

> [!NOTE]
> This project won’t have documentation because it’s for personal use.  
> You’re free to copy the code and adapt it to your needs.  
> If you have questions, feel free to ask me on Discord.

## Running with Docker
```bash
cp .env.example .env
# fill in your tokens and LAVALINK_SERVER_PASSWORD (optional: YT_OAUTH_REFRESH_TOKEN)
docker compose up -d --build
```
Starts `kexobot` and `lavalink` (auto-downloads plugins into the `lavalink-plugins` volume) on a shared Docker network. An optional `spotify-tokener` service is commented out in `docker-compose.yml` for higher-RAM hosts.

## Local Development
Requires Python 3.13+ and [uv](https://docs.astral.sh/uv/).
```bash
uv pip install --system --upgrade -e ".[dev]"
python -m app.main
```
Lint, format, type-check, and test:
```bash
ruff check src tests
ruff format --check src tests
ty check
pytest
```

## Built With
- [discord.py](https://discordpy.readthedocs.io/en/stable/) — Modern, async-ready Discord API wrapper for Python
- [asyncpraw](https://asyncpraw.readthedocs.io/en/stable/) — Asynchronous Reddit API wrapper
- [sonolink](https://github.com/sonolink/sonolink) — Fully async Python Lavalink wrapper
- [Lavalink](https://github.com/lavalink-devs/Lavalink) — Standalone audio sending node
- [httpx](https://www.python-httpx.org/) & [BeautifulSoup](https://www.crummy.com/software/BeautifulSoup/) — Async HTTP client and HTML scraping
- [pymongo](https://www.mongodb.com/docs/languages/python/pymongo-driver/current/) — Async MongoDB driver for Python
- [matplotlib](https://matplotlib.org/) — Library for static and interactive visualizations

## Acknowledgments
- **the.om** — Help with embed timeouts and fixing Discord wrapper / wavelink compatibility issues in Docker
- **dsafxP** — SFDServerBrowser project inspiration
- **chillymosh** — Help fixing wavelink errors

[Python Badge]: https://img.shields.io/badge/python-3670A0?style=for-the-badge&logo=python&logoColor=ffdd54
[Python]: https://www.python.org/

[MongoDB Badge]: https://img.shields.io/badge/MongoDB-%234ea94b.svg?style=for-the-badge&logo=mongodb&logoColor=white
[MongoDB]: https://www.mongodb.com/

[Docker Badge]: https://img.shields.io/badge/docker-%230db7ed.svg?style=for-the-badge&logo=docker&logoColor=white
[Docker]: https://www.docker.com/
