from __future__ import annotations

import datetime

from app.classes.content_monitor import parse_onlinefix_articles

SAMPLE_HTML = """
<div id="dle-content">
  <article class="news">
    <div class="article fixed clr">
      <a class="big-link" href="https://online-fix.me/games/survival/17320-dayz.html"></a>
      <h2 class="title">DayZ (DayZavr) по сети</h2>
      <div class="edit">&nbsp;Обновлено 6 ноября 2026, 02:05.&nbsp;Игра обновлена до версии 1.30.</div>
    </div>
  </article>
  <article class="news">
    <div class="article clr">
      <a class="big-link" href="https://online-fix.me/games/sandbox/18314-pc-store.html"></a>
      <div class="image">
        <img class="lazyload" data-src="https://online-fix.me/uploads/posts/poster1.jpg">
      </div>
      <div class="article-content">
        <div class="inform-panel">
          <span class="info-date">
            <time datetime="2026-12-01T04:21:38+03:00">1 декабря 2026, 04:21</time>
            <i class="fa fa-eye" aria-hidden="true"></i> 69855
          </span>
        </div>
        <h2 class="title">PC Store Together по сети</h2>
        <div class="edit">&nbsp;Обновлено 11 декабря 2026, 18:36.&nbsp;Игра обновлена до версии 1.4.5. Добавлен Steam-Fix V2.</div>
      </div>
    </div>
  </article>
  <div class="game-rating clr"><p>Ignored rating block</p></div>
  <article class="news">
    <div class="article clr">
      <a class="big-link" href="https://online-fix.me/games/simulator/18319-pyramids.html"></a>
      <div class="image">
        <img class="lazyload" data-src="https://online-fix.me/uploads/posts/poster2.jpg">
      </div>
      <div class="article-content">
        <div class="inform-panel">
          <span class="info-date">
            <time datetime="2026-12-11T18:36:43+03:00">11 декабря 2026, 18:36</time>
            <i class="fa fa-eye" aria-hidden="true"></i> 31163
          </span>
        </div>
        <h2 class="title">How They Built the Pyramids Online</h2>
        <div class="edit">&nbsp;</div>
      </div>
    </div>
  </article>
</div>
"""


def test_parse_onlinefix_articles_extracts_updates_and_skips_non_articles() -> None:
    articles = parse_onlinefix_articles(SAMPLE_HTML)

    assert len(articles) == 2

    updated = articles[0]
    assert updated.title == "PC Store Together"
    assert updated.url == "https://online-fix.me/games/sandbox/18314-pc-store.html"
    assert updated.thumbnail == "https://online-fix.me/uploads/posts/poster1.jpg"
    assert updated.views == 69855
    assert updated.published_at == datetime.datetime.fromisoformat(
        "2026-12-01T04:21:38+03:00"
    )
    assert "1.4.5" in updated.edit_text
    assert updated.cache_key == f"{updated.url}|{updated.edit_text}"

    added = articles[1]
    assert added.title == "How They Built the Pyramids"
    assert added.edit_text == ""
    assert added.views == 31163
    assert added.cache_key == added.url


def test_parse_onlinefix_articles_returns_empty_without_container() -> None:
    assert parse_onlinefix_articles("<html><body>empty</body></html>") == []
