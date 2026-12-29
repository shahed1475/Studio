"""Google Trends' daily trending searches for the US, UK and Europe (30 Dec 2026). The feed is faked; no network."""
import datetime as dt
import json

import googletrends

NOW = dt.datetime(2026, 12, 30, 6, 0, tzinfo=dt.timezone.utc)


def feed(*items):
    body = "".join(f"<item><title>{t}</title><ht:approx_traffic>{n}</ht:approx_traffic><pubDate>Tue, 29 Dec 2026</pubDate>"
                   f"<ht:news_item><ht:news_item_title>{h} &amp; more</ht:news_item_title></ht:news_item></item>" for t, n, h in items)
    return f'<?xml version="1.0"?><rss xmlns:ht="https://trends.google.com/trending/rss" version="2.0"><channel>{body}</channel></rss>'


class R:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        pass


def test_the_feed_is_read_and_merged_across_countries(tmp_path):
    feeds = {"US": feed(("Northern lights", "200K+", "Aurora tonight"), ("Super Bowl", "2M+", "Game")), "GB": feed(("Northern lights", "50K+", "Aurora UK"))}

    def get(url, params, headers, timeout):
        if params["geo"] == "DE":
            raise OSError("down")
        return R(feeds[params["geo"]])

    path = googletrends.run(("US", "GB", "DE"), now=NOW, get=get, out_dir=tmp_path)
    d = json.loads(path.read_text())
    assert d["trends"][0] == {"search": "Northern lights", "traffic": 250_000, "geos": ["US", "GB"], "headlines": ["Aurora tonight & more"]}
    assert d["trends"][1]["traffic"] == 2_000_000 and d["failed"][0]["geo"] == "DE"
    assert googletrends.latest(tmp_path)["generated_at"] == "2026-12-30T06:00:00Z"


def test_a_channel_sees_only_the_trends_that_share_its_words():
    trends = [{"search": "Aurora borealis", "headlines": ["Northern lights tonight"]}, {"search": "Election", "headlines": []}]
    assert [t["search"] for t in googletrends.for_channel(trends, ["#northern", "lights"])] == ["Aurora borealis"]
