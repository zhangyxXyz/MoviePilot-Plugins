"""离线模拟多下载器与 IYUU 的并发提交。"""
import errno
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest
from pydantic import ValidationError
from qbittorrentapi.torrents import TorrentInfoList
from transmission_rpc.torrent import Torrent

from app.plugins import brushflow
from app.plugins.brushflow import BrushFlow, BrushTaskConfig, BrushTaskPayload, dedupe
from .test_tags import _make_plugin, _make_task


HASH = "a" * 40


def test_scope_accepts_names_and_keeps_old_tasks_local():
    payload = BrushTaskPayload(name="site", site_id=1, downloader="qb",
                               dedupe_downloaders=["qb", " tr ", "tr"])
    assert BrushTaskConfig(payload.model_dump()).to_dict()["dedupe_downloaders"] == ["qb", "tr"]
    assert _make_task().to_dict()["dedupe_downloaders"] == []
    for names in ["tr", [1], [" "]]:
        with pytest.raises(ValidationError):
            BrushTaskPayload(name="site", site_id=1, downloader="qb", dedupe_downloaders=names)


def setup_add(monkeypatch):
    task = _make_task(dict(dedupe_downloaders=["qb", "tr", "other", "other"], tag="刷流-测试"))
    plugin = _make_plugin(task)
    services = {name: SimpleNamespace(name=name, type="transmission" if name == "tr" else "qbittorrent",
                                      instance=Mock()) for name in task.dedupe_downloaders}
    services["qb"].instance.qbc.torrents_info.return_value = TorrentInfoList([])
    services["qb"].instance.add_torrent.return_value = (True, [])
    services["qb"].instance.get_torrent_id_by_tag.return_value = HASH
    services["tr"].instance.trc.get_torrents.return_value = []
    services["other"].instance.qbc.torrents_info.return_value = TorrentInfoList([])
    helper = Mock()
    helper.get_service.side_effect = lambda name: services.get(name)
    helper.is_downloader.side_effect = lambda kind, service: service.type == kind
    monkeypatch.setattr(BrushFlow, 'service_info', property(lambda self: services["qb"]))
    monkeypatch.setattr(brushflow, "DownloaderHelper", lambda: helper)
    torrent = SimpleNamespace(enclosure="magnet:?xt=urn:btih:" + HASH, site_proxy=False,
                              site_cookie=None, title="同名")
    return plugin, torrent, services, helper


@pytest.mark.parametrize("owner", ["tr", "other"])
def test_same_hash_in_any_state_prevents_add(monkeypatch, owner):
    plugin, torrent, services, helper = setup_add(monkeypatch)
    services["tr"].instance.trc.get_torrents.return_value = (
        [Torrent(fields={"id": 1, "hashString": HASH.upper(), "status": 0})] if owner == "tr" else []
    )
    services["other"].instance.qbc.torrents_info.return_value = TorrentInfoList(
        [{"hash": HASH, "tags": "辅种", "state": "queuedUP"}]
    )
    with pytest.raises(dedupe.DuplicateTorrent, match=owner):
        plugin._BrushFlow__download(torrent)
    services["tr"].instance.trc.get_torrents.assert_called_once_with(ids=[HASH], arguments=["hashString"])
    assert call(name="qb") not in helper.get_service.call_args_list
    for service in services.values():
        service.instance.add_torrent.assert_not_called()


@pytest.mark.parametrize("fault", ["missing", "stale_name", "error", "empty_hash", "short_hash", "invalid"])
def test_peer_unavailable_stops_before_add(monkeypatch, fault):
    plugin, torrent, services, _ = setup_add(monkeypatch)
    api = services["tr"].instance.trc.get_torrents
    if fault == "missing":
        services.pop("tr")
    elif fault == "stale_name":
        services["tr"].name = "other"
    elif fault == "error":
        api.side_effect = RuntimeError("secret")
    else:
        api.return_value = {"invalid": None, "empty_hash": [{}], "short_hash": [{"hashString": HASH[:8]}]}[fault]
    with pytest.raises(dedupe.IdentityUnavailable, match="tr") as exc:
        plugin._BrushFlow__download(torrent)
    assert "secret" not in str(exc.value)
    services["qb"].instance.add_torrent.assert_not_called()


def test_other_site_other_hash_allowed_then_rechecked_before_next_add(monkeypatch):
    plugin, torrent, services, helper = setup_add(monkeypatch)
    peer = services["other"].instance.qbc
    peer.torrents_info.side_effect = [
        TorrentInfoList([{"hash": "b"*40, "name": torrent.title}]),
        TorrentInfoList([{"hash": HASH, "state": "downloading"}]),
    ]
    assert plugin._BrushFlow__download(torrent) == HASH
    assert helper.get_service.call_args_list == [call(name="tr"), call(name="other")]
    peer.torrents_info.assert_called_once_with(torrent_hashes=[HASH])
    peer.torrents_properties.assert_not_called()
    with pytest.raises(dedupe.DuplicateTorrent):
        plugin._BrushFlow__download(torrent, prepared=(torrent.enclosure, None, {HASH}))
    services["qb"].instance.add_torrent.assert_called_once()


def test_magnet_v2_uses_transmission_safe_id():
    candidate = dedupe.content_hashes("magnet:?xt=urn:btmh:1220" + "A"*64)
    assert candidate == {HASH, "a"*64}
    svc = SimpleNamespace(type="transmission", instance=Mock())
    svc.instance.trc.get_torrents.return_value = []
    assert dedupe.inventory(svc, candidates=candidate) == (set(), set())
    svc.instance.trc.get_torrents.assert_called_once_with(ids=[HASH], arguments=["hashString"])


def test_iyuu_guard_starts_before_rpc_releases_partial_locks(monkeypatch):
    plugin, torrent, services, helper = setup_add(monkeypatch)
    # 不在开发机绑定实际套接字。模拟 Linux 抽象地址已被同一网络空间里的 IYUU 使用。
    active = set()

    class Socket:
        key = None

        def __init__(self, *args):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            active.discard(self.key)

        def bind(self, key):
            if key in active:
                raise OSError(errno.EADDRINUSE, "busy")
            self.key = key
            active.add(key)

    monkeypatch.setattr(dedupe, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(dedupe, "socket", SimpleNamespace(socket=Socket, AF_UNIX=1, SOCK_STREAM=1))
    lock = "\x00mp-torrent-add-" + HASH
    active.add(lock)
    with pytest.raises(dedupe.DuplicateTorrent):
        plugin._BrushFlow__download(torrent, prepared=(torrent.enclosure, None, {HASH, "1"*40}))
    assert active == {lock}
    helper.get_service.assert_not_called()
    services["qb"].instance.add_torrent.assert_not_called()
    active.clear()
    services["qb"].instance.add_torrent.side_effect = lambda **kw: lock in active
    assert plugin._BrushFlow__download(torrent) == HASH
    assert not active


def test_qb_native_id_avoids_tag_lookup_and_removes_temp_label(monkeypatch):
    plugin, torrent, services, _ = setup_add(monkeypatch)
    qb = services["qb"].instance
    qb.add_torrent.return_value = (True, [HASH.upper()])
    assert plugin._BrushFlow__download(torrent) == HASH
    qb.get_torrent_id_by_tag.assert_not_called()
    qb.delete_torrents_tag.assert_called_once_with(ids=HASH, tag=qb.add_torrent.call_args.kwargs["tag"][-1])


@pytest.mark.parametrize("result", [(False, []), (True, [HASH, HASH]), (True, ["b"*40]), (True, []), None, OSError("late")])
def test_qb_failed_or_ambiguous_ack_never_claims_another_hash(monkeypatch, result):
    plugin, torrent, services, _ = setup_add(monkeypatch)
    plugin._watch = Mock()
    qb = services["qb"].instance
    if isinstance(result, Exception):
        qb.add_torrent.side_effect = result
    else:
        qb.add_torrent.return_value = result
    qb.get_torrent_id_by_tag.return_value = "c"*40
    with pytest.raises(dedupe.IdentityUnavailable):
        plugin._BrushFlow__download(torrent)
    assert plugin._watch.reserve.call_args.args[:2] == ("qb", HASH)
    if result != (True, []):
        qb.get_torrent_id_by_tag.assert_not_called()
    qb.delete_torrents_tag.assert_not_called()
