"""CARPT 下载事件只补缺失的站内 ID，不保存下载凭据、不代替考核。"""

from types import SimpleNamespace
import pytest

import app.plugins.hitandrun as hr
from .test_manager import setup


URL = "https://carpt.net/download.php?id=125&passkey=SecretHere"
KEY = "a" * 40


@pytest.mark.parametrize("url", [
    "https://carpt.net/download.php?id=125", URL,
    "https://www.carpt.net:443/download.php?passkey=SecretHere&id=125",
])
def test_direct_link(url):
    assert hr.online.carpt_download_id(url, "carpt") == "125"


@pytest.mark.parametrize("url", [
    None, 123, "download.php?id=125", "//carpt.net/download.php?id=125",
    "http://carpt.net/download.php?id=125", "https://audiences.me/download.php?id=125",
    "https://carpt.net.attacker.invalid/download.php?id=125",
    "https://carpt.net@attacker.invalid/download.php?id=125",
    "https://attacker.invalid@carpt.net/download.php?id=125",
    "https://tracker.carpt.net/download.php?id=125", "https://carpt.net:444/download.php?id=125",
    "https://carpt.net:/download.php?id=125", "https://carpt.net/download.php/../download.php?id=125",
    "https://carpt.net/redirect.php?id=125", "https://carpt.net/details.php?id=125",
    "https://carpt.net/down\tload.php?id=125", "https://carpt.net/download.php",
    *["https://carpt.net/download.php?" + query for query in (
        "id", "id=", "passkey=125", "id=0", "id=-1", "id=0125", "id=1.0", "id=１２５",
        "id=125&id=125", "id=125&id=222", "id=&id=125", "id=125&id=", "id=125&%69d=222",
        "id=125&id[]=222", "id=125#id=222", "id=125;id=222", "id=125&redirect=elsewhere",
        "id=1\n25", "id=125&passkey=" + "a"*4100, "id=" + "1"*20,
    )],
])
def test_ambiguous_or_untrusted_link(url):
    assert hr.online.carpt_download_id(url, "carpt") is None


@pytest.fixture
def handler(monkeypatch):
    p, db = setup(monkeypatch)
    monkeypatch.setattr(hr, "add_plugin_once_job", lambda *a, **kw: None)
    p._config.sites[0].adapter = "carpt"

    def notify(page=None, url=URL, adapter="carpt"):
        p._config.sites[0].adapter = adapter
        torrent = SimpleNamespace(site=1, page_url=page, enclosure=url)
        event = SimpleNamespace(event_data={"downloader":"qb", "hash":KEY,
                                            "context":SimpleNamespace(torrent_info=torrent)})
        p.download_added(event)
        assert "SecretHere" not in str(db) and "download.php" not in str(db)
        assert not p.assessment("qb", KEY, 200, [1])["can_transfer"]
        return db["events"]["qb:" + KEY]

    return notify


def test_event_with_missing_page_records_only_the_id(handler):
    item = handler()
    assert item["torrent_ids"] == {"1": "125"} and item["signals"] == {"1": None}
    assert handler("")["torrent_ids"] == {"1": "125"}
    assert not item.get("identity_conflict")


def test_unusable_page_is_not_a_missing_page(handler):
    for page in (" ", "https://bad.invalid/details.php?id=125", "details.php?id=125&id=124"):
        assert "torrent_ids" not in handler(page)


def test_other_adapters_cannot_use_carpt_links(handler):
    assert "torrent_ids" not in handler(adapter="audiences")
    assert "torrent_ids" not in handler(adapter=None)


def test_detail_or_previous_event_contradiction_retains_protection(handler):
    assert handler("/details.php?id=125", url="magnet:other")["torrent_ids"] == {"1":"125"}
    item = handler(url="https://carpt.net/download.php?id=345")
    assert item["identity_conflict"] and item["torrent_ids"] == {"1":"125"}


def test_contradictory_detail_and_download(handler):
    item = handler("/details.php?id=345")
    assert item["identity_conflict"] and item["torrent_ids"] == {"1":"345"}
