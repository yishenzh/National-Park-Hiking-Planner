"""Offline checks for supplementary acquisition."""

import json
from urllib.parse import parse_qs, urlsplit

import pytest

from scripts.fetch_supplementary import (
    activity_url, discover_static_links, discover_listing_queries, listing_links,
)


def test_static_discovery_ignores_unrelated_and_duplicate_links():
    html = '''
    <a href="/thingstodo/unrelated.htm">Unrelated</a>
    <a class="ListingResults-titleLink" href="/thingstodo/yell-one.htm">One</a>
    <a href="/thingstodo/yell-one.htm" class="ListingResults-titleLink">Duplicate</a>
    <a class="ListingResults-titleLink" href="/thingstodo/yell-two.htm">Two</a>
    '''
    assert discover_static_links(html) == [
        "https://www.nps.gov/thingstodo/yell-one.htm",
        "https://www.nps.gov/thingstodo/yell-two.htm",
    ]


@pytest.mark.parametrize("url", [
    "https://example.org/thingstodo/hike.htm",
    "https://www.nps.gov/other/hike.htm",
])
def test_rejects_unexpected_detail_urls(url):
    with pytest.raises(ValueError):
        activity_url(url)


def test_listing_query_requests_all_configured_ids():
    original = '/solr/?q=csPageID:(12^2 OR 34^1)&fl=Title,PageURL&fq=Type:"Things To Do"&start=0&rows=10'
    html = "searchURLReady: " + json.dumps(original)
    [(url, count)] = discover_listing_queries(html)
    params = parse_qs(urlsplit(url).query)
    assert count == 2
    assert params["q"] == ["csPageID:(12^2 OR 34^1)"]
    assert params["fq"] == ['Type:"Things To Do"']
    assert params["rows"] == ["2"]
    assert params["wt"] == ["json"]


def test_listing_links_supports_string_and_single_item_list():
    content = json.dumps({"response": {"numFound": 2, "docs": [
        {"PageURL": "/thingstodo/one.htm"},
        {"PageURL": ["https://www.nps.gov/thingstodo/two.htm"]},
    ]}}).encode()
    assert listing_links(content, 2) == [
        "https://www.nps.gov/thingstodo/one.htm",
        "https://www.nps.gov/thingstodo/two.htm",
    ]


def test_incomplete_listing_is_not_silently_accepted():
    content = json.dumps({"response": {"numFound": 2, "docs": [
        {"PageURL": "/thingstodo/one.htm"},
    ]}}).encode()
    with pytest.raises(ValueError, match="Expected 2"):
        listing_links(content, 2)


def test_unknown_json_shape_is_not_silently_accepted():
    with pytest.raises(ValueError, match="Unrecognized"):
        listing_links(b'{"results": []}', 2)
