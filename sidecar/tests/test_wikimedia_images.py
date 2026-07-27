from travel_planner_agent.tools.wikimedia_images import fetch_wikimedia_image


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


def test_fetch_wikimedia_image_resolves_wikidata_p18_and_commons_metadata(monkeypatch):
    calls = []

    def fake_get(url, params=None, timeout=None):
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
    assert all(call[2] == 10 for call in calls)


def test_fetch_wikimedia_image_returns_none_without_p18(monkeypatch):
    def fake_get(url, params=None, timeout=None):
        if params["action"] == "wbsearchentities":
            return _FakeResponse({"search": [{"id": "Q123", "label": "West Lake"}]})
        return _FakeResponse({"entities": {"Q123": {"claims": {}}}})

    monkeypatch.setattr("travel_planner_agent.tools.wikimedia_images.requests.get", fake_get)

    assert fetch_wikimedia_image("West Lake", "Hangzhou") is None


def test_fetch_wikimedia_image_returns_none_on_request_error(monkeypatch):
    def fake_get(url, params=None, timeout=None):
        raise RuntimeError("network down")

    monkeypatch.setattr("travel_planner_agent.tools.wikimedia_images.requests.get", fake_get)

    assert fetch_wikimedia_image("West Lake", "Hangzhou") is None
