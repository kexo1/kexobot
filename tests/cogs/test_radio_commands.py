from __future__ import annotations

from app.cogs.radio_commands import (
    RadioStation,
    build_station_search_params,
    parse_radio_stations,
    select_best_station,
)


def test_build_station_search_params_search_and_country() -> None:
    params = build_station_search_params(station="  europa 2 ", country="sk", limit=10)
    assert params == {
        "hidebroken": "true",
        "lastcheckok": "1",
        "limit": "10",
        "name": "europa 2",
        "order": "clickcount",
        "reverse": "true",
        "countrycode": "SK",
    }

    title_params = build_station_search_params(
        station="bbc", country="united kingdom", limit=5
    )
    assert title_params["country"] == "United Kingdom"
    assert "countrycode" not in title_params


def test_build_station_search_params_random() -> None:
    params = build_station_search_params(limit=15)
    assert params == {
        "hidebroken": "true",
        "lastcheckok": "1",
        "limit": "15",
        "order": "random",
    }


def test_parse_radio_stations_filters_invalid_entries() -> None:
    payload: list[object] = [
        {
            "name": "Europa 2",
            "url_resolved": "https://stream.bauermedia.sk/europa2.mp3",
            "country": "Slovakia",
            "countrycode": "sk",
            "hls": 0,
            "bitrate": 128,
        },
        {
            "name": "Broken",
            "url_resolved": "",
            "url": "ftp://invalid.example/stream",
        },
        "not-a-dict",
    ]
    stations = parse_radio_stations(payload)
    assert stations == [
        RadioStation(
            name="Europa 2",
            stream_url="https://stream.bauermedia.sk/europa2.mp3",
            country="Slovakia",
            country_code="SK",
            hls=False,
            bitrate=128,
        )
    ]


def test_select_best_station_prefers_non_hls_and_filters_country() -> None:
    hls_station = RadioStation(
        name="BBC Radio 6",
        stream_url="https://example.com/6.m3u8",
        country="The United Kingdom",
        country_code="GB",
        hls=True,
        bitrate=320,
    )
    direct_station = RadioStation(
        name="BBC World Service",
        stream_url="https://example.com/world.mp3",
        country="The United Kingdom",
        country_code="GB",
        hls=False,
        bitrate=56,
    )
    us_station = RadioStation(
        name="NPR",
        stream_url="https://example.com/npr.mp3",
        country="United States of America",
        country_code="US",
        hls=False,
        bitrate=128,
    )

    assert select_best_station([hls_station, direct_station]) == direct_station
    assert (
        select_best_station(
            [hls_station, direct_station, us_station],
            country_filter="united states",
        )
        == us_station
    )
    assert select_best_station([hls_station]) == hls_station
    assert select_best_station([direct_station], country_filter="slovakia") is None
