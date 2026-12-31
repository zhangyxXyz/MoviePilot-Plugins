"""单轮跨端添加和异常场景。仅使用本地测试替身。"""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.plugins import iyuuautoseed as plugin
from app.plugins.iyuuautoseed.dedupe import Inventory, CheckFailed, normalize, reserve

CAR, AUD, THIRD = ("a" * 40, "b" * 40, "c" * 40)


def dl(name, *keys, qb=True):
    client = Mock()
    client.is_inactive.return_value = False
    client.get_torrents.return_value = ([
        {"hash": h, "state": "stoppedUP"} if qb else SimpleNamespace(hashString=h, status=4)
        for h in keys
    ], False)
    return SimpleNamespace(instance=client, name=name, type="qbittorrent" if qb else "transmission")


def setup(*clients):
    helper = Mock()
    helper.get_services.return_value = {c.name: c for c in clients}
    return helper


@pytest.mark.parametrize("raw", ["", None, "A" * 20, "X" * 40, "a" * 41, "1" * 63, "a" * 65])
def test_bad_hash(raw):
    with pytest.raises(CheckFailed):
        normalize(raw)


def test_extra_not_seed_source():
    flow, tr, bx = dl("Flow"), dl("TR", CAR.upper(), qb=False), dl("BX", AUD)
    helper = setup(flow, tr, bx)
    inv = Inventory(helper, ["Flow"], "TR", ["BX", "TR"])
    assert inv.held == {CAR, AUD}
    for key in (CAR, AUD):
        with inv.admission("Flow", [key]) as ok:
            assert not ok
    assert bx.instance.get_torrents.call_count == 1
    helper.get_services.assert_called_once_with(name_filters=["Flow", "BX", "TR"])


@pytest.mark.parametrize("error", [([], True), None, (None, False), ([{}], False), "garbage"])
def test_unreadable_service(error):
    tr = dl("TR")
    tr.instance.get_torrents.return_value = error
    with pytest.raises(CheckFailed):
        Inventory(setup(tr), ["TR"])


def test_offline_not_silently_ignored():
    flow = dl("Flow")
    with pytest.raises(CheckFailed):
        Inventory(setup(flow), ["Flow"], extra=["offline"])
    flow.instance.is_inactive.return_value = True
    with pytest.raises(CheckFailed):
        Inventory(setup(flow), ["Flow"])


def test_repacked_and_arrival_during_request():
    flow, tr = dl("Flow"), dl("TR", qb=False)
    inv = Inventory(setup(flow, tr), ["Flow", "TR"])
    tr.instance.get_torrents.return_value = ([SimpleNamespace(hashString=THIRD)], False)
    with inv.admission("Flow", [CAR, THIRD]) as ok:
        assert not ok
    assert THIRD in inv.held
    tr.instance.get_torrents.return_value = ([], True)
    with pytest.raises(CheckFailed):
        with inv.admission("Flow", [AUD]):
            pytest.fail("offline")
    tr.instance.get_torrents.return_value = ([], False)
    with inv.admission("Flow", [AUD]) as ok:
        assert ok


def test_linux_mutex_and_release(monkeypatch):
    import socket
    from app.plugins.iyuuautoseed import dedupe
    sock = Mock()
    sock.bind.side_effect = OSError("busy")
    sock.__enter__ = Mock(return_value=sock)
    sock.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(dedupe, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(socket, "socket", Mock(return_value=sock))
    with pytest.raises(CheckFailed):
        with reserve({CAR}):
            pytest.fail("double add")
    sock.bind.assert_called_once_with("\0mp-torrent-add-" + CAR)
    sock.__exit__.assert_called_once()


@pytest.mark.parametrize("source,other", [("Flow", "TR"), ("TR", "Flow")])
def test_dorothy_two_ways(monkeypatch, source, other):
    a, b = dl(source, CAR), dl(other, AUD, qb=False)
    p = plugin.IYUUAutoSeed()
    p._inventory = Inventory(setup(a, b), [source, other])
    p._auto_downloader = None
    p._reuse_save_path = False
    p._permanent_error_caches = p._error_caches = p._success_caches = {}
    p.iyuu_helper = Mock()
    p.iyuu_helper.get_seed_info.return_value = ({CAR: {"torrent": [
        {"sid": 1, "info_hash": AUD.upper()}, {"sid": 2, "info_hash": THIRD}
    ]}}, "", 0)
    for method in ("precheck_sites", "log_fallback_candidate_stats", "download_torrent", "save_history"):
        monkeypatch.setattr(p, "_IYUUAutoSeed__" + method, Mock(return_value=False))
    p.exist = 0
    p._IYUUAutoSeed__seed_torrents([{"hash": CAR}], a, {CAR})
    assert p.exist == 1
    d = p._IYUUAutoSeed__download_torrent
    d.assert_called_once()
    assert d.call_args.kwargs["seed"]["info_hash"] == THIRD


def test_persist_dedupe_settings(monkeypatch):
    p = plugin.IYUUAutoSeed()
    monkeypatch.setattr(p, "update_config", Mock())
    monkeypatch.setattr(p, "get_config", Mock(return_value={}))
    monkeypatch.setattr(plugin, "SiteOper", Mock(return_value=SimpleNamespace(list_order_by_pri=lambda: [])))
    p.init_plugin({"enabled": False, "dedupe_downloaders": ["BX"], "downloaders": ["TR"]})
    assert p._downloaders == ["TR"]
    assert p.update_config.call_args.args[0]["dedupe_downloaders"] == ["BX"]


def test_site_repack_aliases():
    from hashlib import sha1, sha256

    raw = b"d12:meta versioni2e4:name4:test6:pieces20:12345678901234567890e"
    content = b"d7:comment6:4:info4:info" + raw + b"e"
    digest = sha256(raw).hexdigest()
    assert plugin.IYUUAutoSeed._IYUUAutoSeed__submission_hashes(CAR, content) == {
        CAR, sha1(raw).hexdigest(), digest, digest[:40]}
    for invalid in [content[:-1], content[:-1] + b"4:info" + raw + b"e", b"html", b"d4:info9:truncatede"]:
        with pytest.raises(CheckFailed):
            plugin.IYUUAutoSeed._IYUUAutoSeed__submission_hashes(CAR, invalid)


def test_selector_uses_native_multi_select(monkeypatch):
    p = plugin.IYUUAutoSeed()
    monkeypatch.setattr(p, "get_config", Mock(return_value={}))
    monkeypatch.setattr(plugin, "SiteOper", Mock(return_value=SimpleNamespace(list_order_by_pri=lambda: [])))
    helper = Mock()
    helper.get_configs.return_value = {"x": SimpleNamespace(name="BX")}
    monkeypatch.setattr(plugin, "DownloaderHelper", lambda: helper)
    form, defaults = p.get_form()
    assert defaults["dedupe_downloaders"] == []
    def fields(nodes):
        for node in nodes:
            if isinstance(node, dict):
                if node.get("props", {}).get("model") == "dedupe_downloaders":
                    yield node
                yield from fields(node.get("content", []))
    field, = fields(form)
    assert field["component"] == "VSelect" and field["props"]["multiple"]
    assert field["props"]["items"][0]["value"] == "BX"


def test_incomplete_inventory_aborts_before_iyuu(monkeypatch):
    p = plugin.IYUUAutoSeed()
    p.iyuu_helper = Mock()
    p._request_rules = {}
    p._downloaders = ["TR", "Flow"]
    p._auto_downloader = None
    p._dedupe_downloaders = ["BX"]
    monkeypatch.setattr(plugin, "DownloaderHelper", lambda: setup(dl("TR"), dl("Flow")))
    p.auto_seed()
    p.iyuu_helper.get_seed_info.assert_not_called()
    assert p._inventory is None


def test_transmission_short_alias():
    tr = dl("TR", qb=False)
    inv = Inventory(setup(tr), ["TR"])
    tr.instance.get_torrents.return_value = ([SimpleNamespace(hash_string=CAR)], False)
    with inv.admission("TR", [CAR + "d" * 24]) as ok:
        assert not ok
    tr.instance.get_torrents.assert_called_with(ids=[CAR])


@pytest.mark.parametrize("offline", [True, False])
def test_duplicate_arrives_while_checking(monkeypatch, offline):
    flow, tr = dl("Flow"), dl("TR", CAR, qb=False)
    flow.instance.get_torrents.return_value = ([
        ready(h)
        for h in [CAR, AUD]], False)
    tr.instance.is_inactive.return_value = offline
    monkeypatch.setattr(plugin, "DownloaderHelper", lambda: setup(flow, tr))
    p = plugin.IYUUAutoSeed()
    p._downloaders = ["Flow", "TR"]
    p._auto_downloader = None
    p._dedupe_downloaders = []
    queued(p, "Flow", CAR, AUD)
    flow.instance.start_torrents.return_value = True
    p.check_recheck_service(flow)
    if offline:
        flow.instance.start_torrents.assert_not_called()
        assert list(p._recheck_torrents["Flow"]) == [CAR, AUD]
    else:
        flow.instance.start_torrents.assert_called_once_with(ids=[AUD])
        assert p._recheck_torrents["Flow"] == {}


def test_actual_target_and_repacked_history(monkeypatch):
    a, b = dl("Flow", CAR), dl("TR", qb=False)
    p = plugin.IYUUAutoSeed()
    p._inventory = Inventory(setup(a, b), ["Flow"], target="TR")
    p._auto_downloader = "TR"
    monkeypatch.setattr(type(p), "auto_service_info", property(lambda self: b))
    p._reuse_save_path = False
    p._permanent_error_caches = p._error_caches = p._success_caches = {}
    p.iyuu_helper = Mock()
    p.iyuu_helper.get_seed_info.return_value = ({CAR: {"torrent": {"sid": 1, "info_hash": AUD}}}, "", 0)
    for method in ("precheck_sites", "log_fallback_candidate_stats", "save_history"):
        monkeypatch.setattr(p, "_IYUUAutoSeed__" + method, Mock())
    monkeypatch.setattr(p, "_IYUUAutoSeed__download_torrent", Mock(return_value=THIRD))
    p._IYUUAutoSeed__seed_torrents([{"hash": CAR}], a, {CAR})
    p._IYUUAutoSeed__save_history.assert_called_once_with(
        current_hash=CAR, downloader="TR", success_torrents=[THIRD])


def ready(key, **changes):
    return dict(dict(hash=key, state="stoppedUP", progress=1, amount_left=0, pieces_num=1, pieces_have=1,
                     tags="已整理, 辅种", added_on=12345, save_path="/data"), **changes)


def queued(p, name, *keys):
    p._labelsafterseed = "已整理,辅种"
    p._recheck_torrents = {name: {k: {"identity": [12345, "/data"], "hashes": [k]} for k in keys}}
    p.save_data = Mock()
    p._auto_rechecked = set()


def test_partial_query_forgets_deleted_and_does_not_reclaim_readded_hash(monkeypatch):
    flow = dl("Flow")
    p = plugin.IYUUAutoSeed()
    queued(p, "Flow", CAR, AUD)
    flow.instance.get_torrents.return_value = ([ready(CAR, state="checkingUP")], False)
    p.check_recheck_service(flow)
    assert list(p._recheck_torrents["Flow"]) == [CAR]
    p.save_data.assert_called_once()
    flow.instance.get_torrents.return_value = ([ready(CAR, state="checkingUP"), ready(AUD, added_on=44444)], False)
    p.check_recheck_service(flow)
    flow.instance.start_torrents.assert_not_called()
    flow.instance.recheck_torrents.assert_not_called()
    p.save_data.assert_called_once()


@pytest.mark.parametrize("changes", [
    {"added_on": 33333}, {"tags": "已整理"}, {"save_path": "/new"}, {"tags": ""},
])
def test_changed_identity_retires_pending_without_resuming(changes):
    flow = dl("Flow")
    p = plugin.IYUUAutoSeed()
    queued(p, "Flow", CAR)
    flow.instance.get_torrents.return_value = ([ready(CAR, **changes)], False)
    p.check_recheck_service(flow)
    assert not p._recheck_torrents["Flow"]
    flow.instance.start_torrents.assert_not_called()
    flow.instance.recheck_torrents.assert_not_called()


@pytest.mark.parametrize("changes", [{}, {"haveValid": 98}, {"haveUnchecked": 1}, {"sizeWhenDone": 80},
                                      {"leftUntilDone": 1}, {"error": 2}])
def test_transmission_wanted_percent_is_not_full_seed(monkeypatch, changes):
    from transmission_rpc.torrent import Torrent

    tr = dl("TR", qb=False)
    monkeypatch.setattr(plugin, "DownloaderHelper", lambda: setup(tr))
    p = plugin.IYUUAutoSeed()
    p._downloaders = ["TR"]
    queued(p, "TR", CAR)
    fields = dict(id=1, hashString=CAR, addedDate=12345, downloadDir="/data", status=0, percentDone=1,
                  labels=["已整理", "辅种"], haveValid=100, totalSize=100, sizeWhenDone=100,
                  leftUntilDone=0, haveUnchecked=0, error=0)
    fields.update(changes)
    tr.instance.trc.get_torrents.return_value = [Torrent(fields=fields)]
    tr.instance.start_torrents.return_value = True
    p.check_recheck_service(tr)
    assert tr.instance.start_torrents.called == (not changes)
    assert bool(p._recheck_torrents["TR"]) == bool(changes)


@pytest.mark.parametrize("result", [(False, []), (True, [AUD]), (True, [CAR, AUD]), (True, []), (True, [CAR.upper()])])
def test_add_receipt_only_allows_actual_torrent(result):
    p = plugin.IYUUAutoSeed()
    p._labelsafterseed = "已整理,辅种"
    p._reuse_save_path = True
    flow = dl("Flow")
    flow.instance.add_torrent.return_value = result
    flow.instance.get_torrent_id_by_tag.return_value = AUD
    key, sent = p._IYUUAutoSeed__download(flow, b"content", "/data", "test", "site", {CAR})
    assert sent == result[0]
    assert key == (CAR if result[1] == [CAR.upper()] else None)
    flow.instance.set_torrent_category.assert_not_called()
    flow.instance.recheck_torrents.assert_not_called()
    flow.instance.start_torrents.assert_not_called()


def test_pending_identity_survives_reload_without_adopting_paused_tags(monkeypatch):
    p = plugin.IYUUAutoSeed()
    queued(p, "Flow", CAR)
    stored = p._recheck_torrents
    monkeypatch.setattr(p, "get_data", Mock(return_value=stored))
    monkeypatch.setattr(p, "update_config", Mock())
    monkeypatch.setattr(p, "get_config", Mock(return_value={}))
    monkeypatch.setattr(plugin, "SiteOper", Mock(return_value=SimpleNamespace(list_order_by_pri=lambda: [])))
    monkeypatch.setattr(plugin, "IyuuHelper", Mock())
    monkeypatch.setattr(plugin, "BackgroundScheduler", Mock())
    monkeypatch.setattr(p, "get_state", lambda: True)
    p.init_plugin({"enabled": True, "downloaders": ["Flow"]})
    assert list(p._recheck_torrents["Flow"]) == [CAR]
    flow = dl("Flow")
    flow.instance.get_torrents.side_effect = [([ready(CAR)], False), ([ready(CAR, added_on=90000)], False)]
    monkeypatch.setattr(plugin, "DownloaderHelper", lambda: setup(flow))
    p.check_recheck_service(flow)
    flow.instance.start_torrents.assert_not_called()
    p.save_data.assert_not_called()
