from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
from conftest import AUTH, TOKEN
from fastapi.testclient import TestClient

from dealer.api.app import create_app
from dealer.feeds import FeedPoller, find_destination, find_origin, find_price, parse_feed
from dealer.providers.demo import DemoProvider
from dealer.store import Store

# Items in Fly4free's real RSS 2.0 shape (WordPress: CDATA categories, RFC 822 dates).
RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"
     xmlns:dc="http://purl.org/dc/elements/1.1/"><channel><title>Fly4free</title>
<item><title>Prices down &#x1F4A5; Cheap last-minute direct flights from the UK to Jamaica from &#163;404</title>
 <link>https://www.fly4free.com/flights/jamaica/</link><pubDate>Mon, 30 Nov 2026 17:00:48 +0000</pubDate>
 <category><![CDATA[Europe]]></category><category><![CDATA[cheap flights from London]]></category>
 <category><![CDATA[london to jamaica]]></category><category><![CDATA[cheap flights to Montego Bay]]></category>
 <guid isPermaLink="false">https://www.fly4free.com/?p=1</guid>
 <description><![CDATA[<p>Direct flights from London and Manchester to Montego Bay.</p>]]></description></item>
<item><title>Malaysia from &#8364;433 return! Cheap Scoot flights from Athens to Kuala Lumpur</title>
 <link>https://www.fly4free.com/flights/kl/</link><pubDate>Mon, 30 Nov 2026 15:00:00 +0000</pubDate>
 <category><![CDATA[athens]]></category><guid isPermaLink="false">https://www.fly4free.com/?p=2</guid>
 <description><![CDATA[Scoot from Athens.]]></description></item>
<item><title>Classic Prague city break &#8212; 4-star stay with breakfast from &#8364;54/night</title>
 <link>https://www.fly4free.com/hotel/</link><category><![CDATA[Hotel]]></category>
 <guid isPermaLink="false">https://www.fly4free.com/?p=3</guid><description>Hotel.</description></item>
<item><title>Greek Islands and Paris Orly: easyJet adds six new routes for 2027</title>
 <link>https://www.fly4free.com/news/</link><category><![CDATA[News]]></category>
 <guid isPermaLink="false">https://www.fly4free.com/?p=4</guid><description>News.</description></item>
<item><title>Non-stop from London, UK to Bangkok, Thailand for only £339 roundtrip</title>
 <link>https://example.com/lon-bkk</link><pubDate>Sun, 29 Nov 2026 09:00:00 GMT</pubDate>
 <guid>lon-bkk</guid><description>Error fare with Thai Airways from Heathrow.</description></item>
</channel></rss>"""

ATOM = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>Deals</title>
<entry><title>Gatwick to Lisbon, Portugal for £29 return</title><id>tag:x,1</id>
 <link rel="alternate" href="https://example.org/lis"/><updated>2026-11-30T08:00:00Z</updated>
 <summary>TAP sale</summary></entry>
</feed>"""

NOW = datetime(2026, 11, 30, 18, 0, tzinfo=UTC)


def test_parse_rss_and_atom():
    items = {i.link: i for i in parse_feed(RSS, "https://www.fly4free.com/feed/")}
    jam = items["https://www.fly4free.com/flights/jamaica/"]
    assert jam.feed == "Fly4free" and jam.price == 404 and jam.currency == "GBP"
    assert jam.origin_match == "london" and jam.destination == "MBJ" and jam.flight
    assert jam.published_at == "2026-11-30T17:00:48+00:00" and "Montego Bay" in jam.summary
    kl = items["https://www.fly4free.com/flights/kl/"]
    assert (kl.price, kl.currency, kl.origin_match, kl.destination) == (433, "EUR", "other", "KUL")
    assert not items["https://www.fly4free.com/hotel/"].flight
    assert not items["https://www.fly4free.com/news/"].flight
    bkk = items["https://example.com/lon-bkk"]
    assert (bkk.price, bkk.origin_match, bkk.destination) == (339, "london", "BKK")

    [lis] = parse_feed(ATOM, "https://deals.example.org/atom")
    assert (lis.title, lis.link, lis.price, lis.origin_match, lis.destination) == (
        "Gatwick to Lisbon, Portugal for £29 return", "https://example.org/lis", 29, "london", "LIS")


def test_extractors():
    assert find_price("from 1,299 EUR") == (1299, "EUR")
    assert find_price("no price here") is None
    assert find_origin("Manchester to Rome", "United Kingdom") == "uk"
    assert find_origin("Flights from LHR") == "london"
    assert find_origin("Paris to Rome") == "other"
    assert find_origin("Direct flights from Brussels to Boa Vista", "london") == "other"
    assert find_origin("Flights from the UK to Jamaica", "cheap flights from London") == "london"
    assert find_origin("Flights from many European cities to Bali", "london; milan") == "london"
    assert find_destination("Cheap flights from Prague to Phuket & Bangkok, Thailand", []) == "HKT"
    assert find_destination("Maldives from £518", []) == "MLE"


def feeds_client(log: list, status: dict):
    def handler(req: httpx.Request):
        log.append(str(req.url))
        assert "Dealer" in req.headers["user-agent"]
        code = status.get(req.url.host, 200)
        if code == "html":  # a bot-check page with status 200
            return httpx.Response(200, content=b"<!DOCTYPE html><html>checking your browser</html>",
                                  headers={"content-type": "text/html"})
        return httpx.Response(code, content=RSS.encode() if code == 200 else b"no")
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_poll_store_and_refusal_backoff():
    store = Store(":memory:")
    log: list = []
    clock = {"now": NOW}
    poller = FeedPoller(store, feeds_client(log, {"www.secretflying.com": "html"}), now=lambda: clock["now"])
    cfg = store.get_settings()
    assert poller.due(cfg)
    run = poller.poll(cfg)
    # Jamaica + Bangkok (London) and KL (other) have prices and are flights; hotel/news are dropped.
    assert run.new == 3 and len(run.errors) == 1 and "web page" in run.errors[0]
    assert not poller.due(store.get_settings())
    assert store.feed_unread(("london", "uk")) == 2  # posts not about London are stored as seen
    assert [i["destination"] for i in store.feed_items(origins=("london",))] == ["MBJ", "BKK"]

    # An hour later: Fly4free again (nothing new), Secret Flying skipped after its refusal.
    clock["now"] = NOW + timedelta(hours=1)
    log.clear()
    run = poller.poll(store.get_settings())
    assert run.new == 0 and log == ["https://www.fly4free.com/feed/"] and run.skipped
    # A day later it is asked again.
    clock["now"] = NOW + timedelta(hours=25)
    log.clear()
    poller.poll(store.get_settings())
    assert len(log) == 2
    src = {s["name"]: s for s in poller.sources(store.get_settings())}
    assert src["Fly4free"]["deals"] == 3 and src["Secret Flying"]["refused_at"]


def test_spotted_api():
    store = Store(":memory:")
    poller = FeedPoller(store, feeds_client([], {}), now=lambda: NOW)
    app = create_app(store, DemoProvider(), auto_scan=False, token=TOKEN, feeds=poller)
    with TestClient(app, base_url="http://127.0.0.1", headers=AUTH) as c:
        far = (datetime.now() + timedelta(days=200)).date().isoformat()
        c.post("/api/watches", json={"name": "Thailand", "destinations": ["BKK"],
                                     "depart_from": datetime.now().date().isoformat(), "depart_to": far})
        r = c.post("/api/feeds/refresh").json()
        assert r["new"] >= 3 and r["feeds"]["unread"] >= 2
        items = c.get("/api/spotted").json()["items"]
        bkk = next(i for i in items if i["destination"] == "BKK")
        assert bkk["destination_name"] == "Bangkok" and bkk["watches"][0]["name"] == "Thailand"
        assert all(i["origin_match"] != "other" for i in items)
        assert any(i["origin_match"] == "other" for i in c.get("/api/spotted?show=all").json()["items"])
        assert c.post(f"/api/spotted/{bkk['id']}/status", json={"status": "dismissed"}).json()["ok"]
        assert all(i["id"] != bkk["id"] for i in c.get("/api/spotted").json()["items"])
        c.post("/api/spotted/mark-seen")
        assert c.get("/api/status").json()["feeds"]["unread"] == 0
        assert c.put("/api/settings", json={"feed_urls": ["not a url"]}).status_code == 422
        s = c.put("/api/settings", json={"feed_urls": [" https://a.example/feed ", ""]}).json()["settings"]
        assert s["feed_urls"] == ["https://a.example/feed"]


def test_feed_links_are_http_only():
    xml = (b'<?xml version="1.0"?><rss><channel><title>t</title>'
           b"<item><title>London to Rome from \xc2\xa339</title><link>javascript:alert(1)</link><guid>a1</guid></item>"
           b"<item><title>London to Oslo from \xc2\xa349</title><link> https://ok.example/x </link></item>"
           b"</channel></rss>")
    items = parse_feed(xml, "t")
    assert [i.link for i in items] == ["", "https://ok.example/x"]
