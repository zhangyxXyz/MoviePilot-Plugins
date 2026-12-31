from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.plugins.hitandrun.gateway import Gateway


@pytest.mark.parametrize(
    ("service_type", "client_attr", "list_method"),
    [("qbittorrent", "qbc", "torrents_info"), ("transmission", "trc", "get_torrents")],
)
def test_snapshot_retries_with_current_downloader_connection(monkeypatch, service_type, client_attr, list_method):
    monkeypatch.setattr(Gateway, "read_sites", staticmethod(list))
    gateway = Gateway([])
    instance = SimpleNamespace(is_inactive=lambda: False, **{client_attr: None})
    gateway.helper = Mock()
    gateway.helper.get_service.return_value = SimpleNamespace(type=service_type, instance=instance)

    with pytest.raises(RuntimeError, match="尚未建立连接"):
        gateway.snapshot("test")

    offline_client = Mock()
    getattr(offline_client, list_method).return_value = None
    setattr(instance, client_attr, offline_client)
    with pytest.raises(RuntimeError, match="未返回任务列表"):
        gateway.snapshot("test")

    recovered_client = Mock()
    getattr(recovered_client, list_method).return_value = []
    recovered_instance = SimpleNamespace(is_inactive=lambda: False, **{client_attr: recovered_client})
    gateway.helper.get_service.return_value = SimpleNamespace(type=service_type, instance=recovered_instance)
    assert gateway.snapshot("test") == []
    getattr(offline_client, list_method).assert_called_once()
    getattr(recovered_client, list_method).assert_called_once()


HASH = "a" * 40
DETAIL = "https://audiences.me/details.php?id=123&extra=never-save-this-value"


def make_gateway(monkeypatch, service_type):
    sites = [
        {"id": 1, "url": "https://audiences.me/"},
        {"id": 2, "url": "https://carpt.net/"},
    ]
    monkeypatch.setattr(Gateway, "read_sites", staticmethod(lambda: sites))
    rule = SimpleNamespace(site_id=1, detection="detail", adapter="audiences", tracker_hosts=[])
    gateway = Gateway([rule])
    client = Mock()
    instance = SimpleNamespace(is_inactive=lambda: False, qbc=client, trc=client)
    gateway.helper = Mock()
    gateway.helper.get_service.return_value = SimpleNamespace(type=service_type, instance=instance)
    return gateway, client, rule


def transmission_task(**kwargs):
    return dict(
        hashString=HASH,
        addedDate=123,
        labels=["辅种", "H&R"],
        comment=DETAIL,
        trackerStats=[{"announce": "https://t.audiences.me/announce"}],
    ) | kwargs


@pytest.mark.parametrize(
    "comment,expected",
    [
        (DETAIL, "123"),
        (f"ADWeb\n{DETAIL}", "123"),
        (f"ADWeb\r\n{DETAIL}\r\n{DETAIL}", "123"),
        (f"{DETAIL}\nhttps://carpt.net/details.php?id=123", None),
        (f"ADWeb\n{DETAIL}\nhttps://audiences.me/details.php?id=555", None),
        (f"details.php?id=456\n{DETAIL}", None),
        (f"ADWeb {DETAIL}", None),
        ("https://www.audiences.me/details.php?id=456", "456"),
        ("https://user:pass@audiences.me/details.php?id=1", None),
        ("https://audiences.me.evil.invalid/details.php?id=1", None),
        ("https://audiences.me:400/details.php?id=1", None),
        ("http://audiences.me/details.php?id=1", None),
        ("https://carpt.net/details.php?id=1", None),
        ("details.php?id=1", None),
        ("https://audiences.me/details.php?id=10&id=20", None),
        ("https://audiences.me/details.php?id=&id=20", None),
        ("https://audiences.me/details.php?id=+2", None),
        ("https://audiences.me/details.php?id=0", None),
        ("https://audiences.me/download.php?id=1", None),
        ("https://audiences.me/details.php?id=1\nhttps://audiences.me/details.php?id=2", None),
        ("https://[invalid", None),
        (None, None),
    ],
)
def test_comment_is_an_id_hint_only(monkeypatch, comment, expected):
    gateway, client, _ = make_gateway(monkeypatch, "transmission")
    client.get_torrents.return_value = [transmission_task(comment=comment)]
    row, = gateway.snapshot("tr")
    assert "comment" in client.get_torrents.call_args.kwargs["arguments"]
    assert row["detail_id"] == expected
    assert "comment" not in row and "never-save-this-value" not in str(row)


@pytest.mark.parametrize("host", ["t.carpt.net", "tracker.invalid", "[malformed"])
def test_comment_requires_one_confirmed_site(monkeypatch, host):
    gateway, client, _ = make_gateway(monkeypatch, "transmission")
    item = transmission_task()
    item["trackerStats"].append({"announce": f"https://{host}/announce"})
    client.get_torrents.return_value = [item]
    assert gateway.snapshot("tr")[0]["detail_id"] is None


def test_inactive_or_wrong_site_cannot_use_comments(monkeypatch):
    gateway, client, rule = make_gateway(monkeypatch, "transmission")
    client.get_torrents.return_value = [transmission_task()]
    rule.detection = "all"
    assert gateway.snapshot("tr")[0]["detail_id"] is None
    rule.detection = "detail"
    gateway.sites[1]["is_active"] = False
    assert gateway.snapshot("tr")[0]["detail_id"] is None
    gateway.sites[1].update(url="https://foo.invalid/", is_active=True)
    rule.tracker_hosts = ["t.audiences.me"]
    assert gateway.snapshot("tr")[0]["detail_id"] is None


def test_qb_properties_only_on_single_matching_request(monkeypatch):
    gateway, client, rule = make_gateway(monkeypatch, "qbittorrent")
    client.torrents_info.return_value = [dict(hash=HASH, added_on=123)]
    client.torrents_trackers.return_value = [
        dict(url="https://t.audiences.me/announce"),
        dict(tier=-1, url="** [DHT] **"),
    ]
    client.torrents_properties.return_value = {"comment": DETAIL}
    assert gateway.snapshot("qb")[0]["detail_id"] is None
    client.torrents_properties.assert_not_called()
    assert gateway.detail_id("qb", HASH, rule) == "123"
    client.torrents_properties.assert_called_once_with(torrent_hash=HASH)
    client.torrents_info.return_value[0]["comment"] = DETAIL
    assert gateway.snapshot("qb")[0]["detail_id"] == "123"
    assert gateway.detail_id("qb", HASH, rule) == "123"
    client.torrents_trackers.return_value.append(dict(url="https://tracker.invalid/announce"))
    assert gateway.detail_id("qb", HASH, rule) is None
    assert gateway.detail_id("qb", "invalid", rule) is None
    assert gateway.detail_id("qb", "b" * 40, rule) is None
    assert client.torrents_properties.call_count == 1


@pytest.mark.parametrize(
    "current",
    [
        transmission_task(hashString="b" * 40),
        transmission_task(addedDate=124),
        transmission_task(labels=["辅种", "H&R", "保留"]),
        transmission_task(labels=None),
        transmission_task(labels=["辅种"]),
    ],
)
def test_label_write_requires_same_identity_and_snapshot(monkeypatch, current):
    gateway, client, _ = make_gateway(monkeypatch, "transmission")
    client.get_torrents.return_value = [current]
    with pytest.raises(RuntimeError):
        gateway.hr_tags("tr", HASH, remove={"H&R"}, added_at=123, expected_tags=["辅种", "H&R"])
    client.change_torrent.assert_not_called()


@pytest.mark.parametrize("label", ["保留", "辅种", "勿删", "刷流", "转移做种", "H&R,辅种", "H&R\n保留"])
def test_cannot_remove_source_or_manual_labels(monkeypatch, label):
    gateway, client, _ = make_gateway(monkeypatch, "qbittorrent")
    with pytest.raises(RuntimeError):
        gateway.hr_tags("qb", HASH, remove={label}, added_at=123)
    client.torrents_remove_tags.assert_not_called()


@pytest.mark.parametrize("lost", [True, False])
def test_transmission_confirms_all_unrelated_labels_survive(monkeypatch, lost):
    gateway, client, _ = make_gateway(monkeypatch, "transmission")
    client.get_torrents.side_effect = [
        [transmission_task()],
        [transmission_task(labels=[] if lost else ["辅种", "用户新标签"])],
    ]
    params = dict(remove={"H&R"}, added_at=123, expected_tags=["辅种", "H&R"])
    if lost:
        with pytest.raises(RuntimeError, match="未确认"):
            gateway.hr_tags("tr", HASH, **params)
    else:
        gateway.hr_tags("tr", HASH, **params)
    client.change_torrent.assert_called_once_with(ids=[HASH], labels=["辅种"])


def test_qb_combined_tag_write_stops_if_source_changes(monkeypatch):
    gateway, client, _ = make_gateway(monkeypatch, "qbittorrent")
    client.torrents_info.side_effect = [
        [dict(hash=HASH, tags="辅种, H&R", added_on=123)],
        [dict(hash=HASH, tags="辅种, H&R, H&R待核验, 保留", added_on=123)],
    ]
    with pytest.raises(RuntimeError, match="保留原标签"):
        gateway.hr_tags("qb", HASH, add={"H&R待核验"}, remove={"H&R"},
                        added_at=123, expected_tags={"辅种", "H&R"})
    client.torrents_add_tags.assert_called_once_with(torrent_hashes=HASH, tags="H&R待核验")
    client.torrents_remove_tags.assert_not_called()
