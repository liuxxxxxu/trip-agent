from travel_planner_agent.tools.wikimedia_images import (
    WIKIMEDIA_TIMEOUT_SECONDS,
    fetch_wikimedia_image,
)


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


def test_fetch_wikimedia_image_resolves_wikidata_p18_and_commons_metadata(monkeypatch):
    calls = []

    def fake_get(url, params=None, timeout=None, headers=None):
        calls.append((url, params, timeout))
        if "wikidata.org" in url and params["action"] == "wbsearchentities":
            return _FakeResponse(
                {
                    "search": [
                        {"id": "Q123", "label": "West Lake", "description": "lake in Hangzhou"},
                    ]
                }
            )
        if "wikidata.org" in url and params["action"] == "wbgetentities":
            return _FakeResponse(
                {
                    "entities": {
                        "Q123": {
                            "claims": {
                                "P18": [
                                    {
                                        "mainsnak": {
                                            "datavalue": {
                                                "value": "West Lake Hangzhou.jpg"
                                            }
                                        }
                                    }
                                ]
                            }
                        }
                    }
                }
            )
        if "commons.wikimedia.org" in url:
            return _FakeResponse(
                {
                    "query": {
                        "pages": {
                            "42": {
                                "title": "File:West Lake Hangzhou.jpg",
                                "imageinfo": [
                                    {
                                        "thumburl": "https://upload.wikimedia.org/thumb/west-lake.jpg",
                                        "descriptionurl": "https://commons.wikimedia.org/wiki/File:West_Lake_Hangzhou.jpg",
                                        "extmetadata": {
                                            "Artist": {"value": "Example Author"},
                                            "LicenseShortName": {"value": "CC BY-SA 4.0"},
                                        },
                                    }
                                ],
                            }
                        }
                    }
                }
            )
        raise AssertionError(f"unexpected URL {url}")

    monkeypatch.setattr("travel_planner_agent.tools.wikimedia_images.requests.get", fake_get)

    image = fetch_wikimedia_image("West Lake", "Hangzhou")

    assert image is not None
    assert image.image_url == "https://upload.wikimedia.org/thumb/west-lake.jpg"
    assert image.image_source == "Wikimedia Commons"
    assert image.image_credit == "Example Author"
    assert image.image_license == "CC BY-SA 4.0"
    assert image.image_page_url == "https://commons.wikimedia.org/wiki/File:West_Lake_Hangzhou.jpg"
    assert calls[0][1]["search"] == "Hangzhou West Lake"
    assert all(call[2] == WIKIMEDIA_TIMEOUT_SECONDS for call in calls)
    assert all(call[1].get("action") for call in calls if "wikidata.org" in call[0])


def test_fetch_wikimedia_image_sends_user_agent_header(monkeypatch):
    headers_seen = []

    def fake_get(url, params=None, timeout=None, headers=None):
        headers_seen.append(headers or {})
        if "wikidata.org" in url and params["action"] == "wbsearchentities":
            return _FakeResponse(
                {
                    "search": [
                        {
                            "id": "Q123",
                            "label": "West Lake",
                            "description": "lake in Hangzhou",
                        },
                    ]
                }
            )
        if "wikidata.org" in url and params["action"] == "wbgetentities":
            return _FakeResponse({"entities": {"Q123": _wikidata_entity("west-lake.jpg")}})
        return _FakeResponse(_commons_payload("west-lake.jpg"))

    monkeypatch.setattr("travel_planner_agent.tools.wikimedia_images.requests.get", fake_get)

    fetch_wikimedia_image("West Lake", "Hangzhou")

    assert headers_seen
    assert all("User-Agent" in headers for headers in headers_seen)


def test_fetch_wikimedia_image_uses_chinese_search_for_chinese_place_names(monkeypatch):
    search_languages = []

    def fake_get(url, params=None, timeout=None, headers=None):
        if "wikidata.org" in url and params["action"] == "wbsearchentities":
            search_languages.append(params["language"])
            if params["language"] == "zh":
                return _FakeResponse(
                    {
                        "search": [
                            {
                                "id": "Qvalid",
                                "label": "东方明珠广播电视塔",
                                "description": "位于上海浦东新区陆家嘴的电视塔",
                            }
                        ]
                    }
                )
            return _FakeResponse({"search": []})
        if "wikidata.org" in url and params["action"] == "wbgetentities":
            return _FakeResponse(
                {
                    "entities": {
                        "Qvalid": _wikidata_entity("Oriental Pearl Tower.jpg")
                    }
                }
            )
        filename = params["titles"].removeprefix("File:")
        return _FakeResponse(_commons_payload(filename))

    monkeypatch.setattr("travel_planner_agent.tools.wikimedia_images.requests.get", fake_get)

    image = fetch_wikimedia_image("东方明珠广播电视塔", "上海")

    assert image is not None
    assert image.image_url.endswith("Oriental Pearl Tower.jpg")
    assert search_languages[0] == "zh"


def test_fetch_wikimedia_image_returns_none_without_p18(monkeypatch):
    def fake_get(url, params=None, timeout=None, headers=None):
        if params["action"] == "wbsearchentities":
            return _FakeResponse({"search": [{"id": "Q123", "label": "West Lake"}]})
        if params["action"] == "wbgetentities":
            return _FakeResponse({"entities": {"Q123": {"claims": {}}}})
        return _FakeResponse({"query": {"pages": {}}})

    monkeypatch.setattr("travel_planner_agent.tools.wikimedia_images.requests.get", fake_get)

    assert fetch_wikimedia_image("West Lake", "Hangzhou") is None


def test_fetch_wikimedia_image_falls_back_to_commons_search_without_p18(monkeypatch):
    calls = []

    def fake_get(url, params=None, timeout=None, headers=None):
        calls.append((url, params))
        if "wikidata.org" in url and params["action"] == "wbsearchentities":
            return _FakeResponse({"search": [{"id": "Q123", "label": "Old East Gate"}]})
        if "wikidata.org" in url and params["action"] == "wbgetentities":
            return _FakeResponse({"entities": {"Q123": {"claims": {}}}})
        if "commons.wikimedia.org" in url and params.get("generator") == "search":
            return _FakeResponse(_commons_payload("old-east-gate.jpg"))
        raise AssertionError(f"unexpected call {url} {params}")

    monkeypatch.setattr("travel_planner_agent.tools.wikimedia_images.requests.get", fake_get)
    image = fetch_wikimedia_image("Old East Gate", "Nanjing")

    assert image is not None
    assert image.image_url.endswith("old-east-gate.jpg")
    commons_search = [params for url, params in calls if "commons.wikimedia.org" in url][0]
    assert commons_search["gsrsearch"] == "Nanjing Old East Gate"
    assert commons_search["gsrnamespace"] == 6


def test_fetch_wikimedia_image_falls_back_to_commons_search_without_wikidata_match(monkeypatch):
    calls = []

    def fake_get(url, params=None, timeout=None, headers=None):
        calls.append((url, params))
        if "wikidata.org" in url and params["action"] == "wbsearchentities":
            return _FakeResponse({"search": []})
        if "commons.wikimedia.org" in url and params.get("generator") == "search":
            return _FakeResponse(_commons_payload("laomendong.jpg"))
        raise AssertionError(f"unexpected call {url} {params}")

    monkeypatch.setattr("travel_planner_agent.tools.wikimedia_images.requests.get", fake_get)
    image = fetch_wikimedia_image("老门东", "南京")

    assert image is not None
    assert image.image_url.endswith("laomendong.jpg")
    commons_searches = [
        params["gsrsearch"] for url, params in calls if "commons.wikimedia.org" in url
    ]
    assert "Nanjing Laomendong" in commons_searches


def test_fetch_wikimedia_image_returns_none_after_specific_misses(monkeypatch):
    commons_searches = []

    def fake_get(url, params=None, timeout=None, headers=None):
        if "wikidata.org" in url and params["action"] == "wbsearchentities":
            return _FakeResponse({"search": []})
        if "commons.wikimedia.org" in url and params.get("generator") == "search":
            commons_searches.append(params["gsrsearch"])
            return _FakeResponse({"query": {"pages": {}}})
        raise AssertionError(f"unexpected call {url} {params}")

    monkeypatch.setattr("travel_planner_agent.tools.wikimedia_images.requests.get", fake_get)
    image = fetch_wikimedia_image("无想水镇景区", "南京")

    assert image is None
    assert "Nanjing landmarks" not in commons_searches


def test_fetch_wikimedia_image_continues_after_commons_search_error(monkeypatch):
    commons_attempts = 0

    def fake_get(url, params=None, timeout=None, headers=None):
        nonlocal commons_attempts
        if "wikidata.org" in url and params["action"] == "wbsearchentities":
            return _FakeResponse({"search": []})
        if "commons.wikimedia.org" in url and params.get("generator") == "search":
            commons_attempts += 1
            if commons_attempts == 1:
                raise RuntimeError("first Commons query timed out")
            return _FakeResponse(_commons_payload("fallback.jpg"))
        raise AssertionError(f"unexpected call {url} {params}")

    monkeypatch.setattr("travel_planner_agent.tools.wikimedia_images.requests.get", fake_get)
    image = fetch_wikimedia_image("无想水镇景区", "南京")

    assert image is not None
    assert image.image_url.endswith("fallback.jpg")
    assert commons_attempts == 2


def test_fetch_wikimedia_image_searches_extra_alias_terms(monkeypatch):
    commons_searches = []

    def fake_get(url, params=None, timeout=None, headers=None):
        if "wikidata.org" in url and params["action"] == "wbsearchentities":
            return _FakeResponse({"search": []})
        if "commons.wikimedia.org" in url and params.get("generator") == "search":
            commons_searches.append(params["gsrsearch"])
            if params["gsrsearch"] == "Happy Valley Shanghai":
                return _FakeResponse(_commons_payload("happy-valley-shanghai.jpg"))
            return _FakeResponse({"query": {"pages": {}}})
        raise AssertionError(f"unexpected call {url} {params}")

    monkeypatch.setattr("travel_planner_agent.tools.wikimedia_images.requests.get", fake_get)

    image = fetch_wikimedia_image(
        "上海欢乐谷",
        "上海",
        extra_search_terms=["Happy Valley Shanghai"],
    )

    assert image is not None
    assert image.image_url.endswith("happy-valley-shanghai.jpg")
    assert commons_searches[0] == "Happy Valley Shanghai"


def test_fetch_wikimedia_image_does_not_search_bare_foreign_alias_without_city(monkeypatch):
    commons_searches = []

    def fake_get(url, params=None, timeout=None, headers=None):
        if "wikipedia.org" in url or "wikidata.org" in url:
            return _FakeResponse({"query": {"pages": {}}, "search": []})
        if "commons.wikimedia.org" in url and params.get("generator") == "search":
            commons_searches.append(params["gsrsearch"])
            return _FakeResponse({"query": {"pages": {}}})
        raise AssertionError(f"unexpected call {url} {params}")

    monkeypatch.setattr("travel_planner_agent.tools.wikimedia_images.requests.get", fake_get)

    fetch_wikimedia_image("比斯特上海购物村精品奥特莱斯", "上海", extra_search_terms=["Bicester"])

    assert "Shanghai Bicester" in commons_searches
    assert "Bicester" not in commons_searches


def test_fetch_wikimedia_image_uses_wikipedia_page_image(monkeypatch):
    calls = []

    def fake_get(url, params=None, timeout=None, headers=None):
        calls.append((url, params))
        if "wikipedia.org" in url:
            return _FakeResponse(
                {
                    "query": {
                        "pages": {
                            "123": {
                                "title": "Shanghai Ocean Aquarium",
                                "thumbnail": {
                                    "source": "https://upload.wikimedia.org/thumb/aquarium.jpg"
                                },
                                "fullurl": "https://en.wikipedia.org/wiki/Shanghai_Ocean_Aquarium",
                            }
                        }
                    }
                }
            )
        raise AssertionError(f"unexpected call {url} {params}")

    monkeypatch.setattr("travel_planner_agent.tools.wikimedia_images.requests.get", fake_get)

    image = fetch_wikimedia_image(
        "上海海洋水族馆",
        "上海",
        extra_search_terms=["Shanghai Ocean Aquarium"],
    )

    assert image is not None
    assert image.image_url == "https://upload.wikimedia.org/thumb/aquarium.jpg"
    assert image.image_source == "Wikipedia"
    assert image.image_page_url == "https://en.wikipedia.org/wiki/Shanghai_Ocean_Aquarium"
    assert calls[0][1]["gsrsearch"] == "Shanghai Ocean Aquarium"


def test_fetch_wikimedia_image_rejects_unrelated_wikipedia_page_image(monkeypatch):
    def fake_get(url, params=None, timeout=None, headers=None):
        if "wikipedia.org" in url:
            return _FakeResponse(
                {
                    "query": {
                        "pages": {
                            "123": {
                                "title": "Hubei",
                                "thumbnail": {
                                    "source": "https://upload.wikimedia.org/thumb/hubei.svg.png"
                                },
                                "fullurl": "https://en.wikipedia.org/wiki/Hubei",
                            }
                        }
                    }
                }
            )
        if "commons.wikimedia.org" in url:
            return _FakeResponse({"query": {"pages": {}}})
        if "wikidata.org" in url:
            return _FakeResponse({"search": []})
        raise AssertionError(f"unexpected call {url} {params}")

    monkeypatch.setattr("travel_planner_agent.tools.wikimedia_images.requests.get", fake_get)

    image = fetch_wikimedia_image("美兰湖景区", "上海")

    assert image is None


def test_fetch_wikimedia_image_returns_none_on_request_error(monkeypatch):
    def fake_get(url, params=None, timeout=None, headers=None):
        raise RuntimeError("network down")

    monkeypatch.setattr("travel_planner_agent.tools.wikimedia_images.requests.get", fake_get)

    assert fetch_wikimedia_image("West Lake", "Hangzhou") is None


def _wikidata_entity(filename=None):
    claims = {}
    if filename is not None:
        claims["P18"] = [
            {"mainsnak": {"datavalue": {"value": filename}}}
        ]
    return {"claims": claims}


def _commons_payload(filename):
    return {
        "query": {
            "pages": {
                "42": {
                    "imageinfo": [
                        {
                            "thumburl": f"https://upload.wikimedia.org/{filename}",
                            "descriptionurl": f"https://commons.wikimedia.org/wiki/File:{filename}",
                            "extmetadata": {},
                        }
                    ]
                }
            }
        }
    }


def test_fetch_wikimedia_image_skips_wrong_first_search_candidate(monkeypatch):
    def fake_get(url, params=None, timeout=None, headers=None):
        if params["action"] == "wbsearchentities":
            return _FakeResponse(
                {
                    "search": [
                        {
                            "id": "Qwrong",
                            "label": "West Lake Museum",
                            "description": "museum in Beijing",
                        },
                        {
                            "id": "Qvalid",
                            "label": "West Lake",
                            "description": "freshwater lake in Hangzhou",
                        },
                    ]
                }
            )
        if params["action"] == "wbgetentities":
            return _FakeResponse(
                {
                    "entities": {
                        "Qwrong": _wikidata_entity("wrong.jpg"),
                        "Qvalid": _wikidata_entity("west-lake.jpg"),
                    }
                }
            )
        filename = params["titles"].removeprefix("File:")
        return _FakeResponse(_commons_payload(filename))

    monkeypatch.setattr("travel_planner_agent.tools.wikimedia_images.requests.get", fake_get)

    image = fetch_wikimedia_image("West Lake", "Hangzhou")

    assert image is not None
    assert image.image_url.endswith("west-lake.jpg")


def test_fetch_wikimedia_image_continues_after_matching_candidate_without_p18(monkeypatch):
    def fake_get(url, params=None, timeout=None, headers=None):
        if params["action"] == "wbsearchentities":
            return _FakeResponse(
                {
                    "search": [
                        {
                            "id": "Qnoimage",
                            "label": "West Lake",
                            "description": "lake in Hangzhou",
                        },
                        {
                            "id": "Qvalid",
                            "label": "West Lake Scenic Area",
                            "description": "scenic area in Hangzhou",
                        },
                    ]
                }
            )
        if params["action"] == "wbgetentities":
            return _FakeResponse(
                {
                    "entities": {
                        "Qnoimage": _wikidata_entity(),
                        "Qvalid": _wikidata_entity("west-lake-scenic-area.jpg"),
                    }
                }
            )
        filename = params["titles"].removeprefix("File:")
        return _FakeResponse(_commons_payload(filename))

    monkeypatch.setattr("travel_planner_agent.tools.wikimedia_images.requests.get", fake_get)

    image = fetch_wikimedia_image("West Lake", "Hangzhou")

    assert image is not None
    assert image.image_url.endswith("west-lake-scenic-area.jpg")
