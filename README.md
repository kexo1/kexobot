<div align="center">

[![Python Badge]][Python]
[![MongoDB Badge]][MongoDB]
[![Docker Badge]][Docker]

# KexoBOT

</div>

Discord Python bot used for:

- **Automation** — Manages a MongoDB database, fetches Superfighters Deluxe server status, scrapes and sends info from various websites
- **Music** — Uses `sonolink` with a bundled Lavalink node (and public Lavalink fallback) to play YouTube, Spotify, SoundCloud, and radio streams
- **Fun** — Includes commands for trolling friends and pulling memes from Reddit

> [!NOTE]
> This project won’t have documentation because it’s for personal use.  
> You’re free to copy the code and adapt it to your needs.  
> If you have questions, feel free to ask me on Discord.


## Running with Docker
```bash
cp .env.example .env
# fill in your tokens and LAVALINK_SERVER_PASSWORD
docker compose up -d --build
```
Starts `kexobot`, `lavalink` (auto-downloads plugins into the `lavalink-plugins` volume), and `spotify-tokener` on a shared Docker network.

## Built With
- [discord.py](https://discordpy.readthedocs.io/en/stable/) — Modern, async-ready Discord API wrapper for Python
- [asyncpraw](https://asyncpraw.readthedocs.io/en/stable/) — Asynchronous Reddit API wrapper
- [sonolink](https://github.com/sonolink/sonolink) — Fully async Python Lavalink wrapper
- [Lavalink](https://github.com/lavalink-devs/Lavalink) — Standalone audio sending node (with [spotify-tokener](https://github.com/topi314/spotify-tokener))
- [pymongo](https://www.mongodb.com/docs/languages/python/pymongo-driver/current/) — MongoDB driver for Python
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
