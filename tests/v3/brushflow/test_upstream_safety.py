from types import SimpleNamespace
from unittest.mock import Mock

from app.plugins import brushflow
from app.plugins.brushflow import BrushFlow

from .test_tags import TORRENT_BYTES, TORRENT_HASH, _make_plugin, _make_task


GIB = 1024**3


def test_invalid_direct_response_is_never_sent_to_downloader(monkeypatch):
    plugin = _make_plugin(_make_task({"dedupe_hash": False}))
    downloader = Mock()
    service = SimpleNamespace(instance=downloader)
    monkeypatch.setattr(BrushFlow, "service_info", property(lambda self: service))
    chain = Mock()
    chain.download_torrent.return_value = (b"<html>Please log in</html>", None, None)
    monkeypatch.setattr(brushflow, "DownloadChain", lambda: chain)
    torrent = SimpleNamespace(
        enclosure="https://example.test/download", site_proxy=False,
        site_cookie="session=unit-test", title="seed",
    )

    assert plugin._BrushFlow__download(torrent) is None
    downloader.add_torrent.assert_not_called()


def test_invalid_indirect_response_backs_off_then_retries(monkeypatch):
    plugin = _make_plugin(_make_task({"dedupe_hash": False, "tag": "test"}))
    downloader = Mock()
    downloader.add_torrent.return_value = (True, [])
    downloader.get_torrent_id_by_tag.return_value = TORRENT_HASH
    service = SimpleNamespace(instance=downloader)
    monkeypatch.setattr(BrushFlow, "service_info", property(lambda self: service))
    monkeypatch.setattr(brushflow, "DownloaderHelper", lambda: Mock())
    response = SimpleNamespace(ok=True, content=b'{"error":"unavailable"}')
    http = Mock()
    http.get_res.return_value = response
    request_utils = Mock(return_value=http)
    monkeypatch.setattr(brushflow, "RequestUtils", request_utils)
    store = {}
    monkeypatch.setattr(plugin, "_current_task_data", lambda key, default: store.get(key, default))
    monkeypatch.setattr(plugin, "_save_current_task_data", store.__setitem__)
    torrent = SimpleNamespace(
        enclosure="[]https://example.test/download", title="seed", site=1,
        page_url=None, site_proxy=False, site_cookie="session=unit-test", site_ua=None,
    )

    assert plugin._BrushFlow__download(torrent) is None
    assert plugin._BrushFlow__download(torrent) is None
    http.get_res.assert_called_once()
    assert request_utils.call_args.kwargs["cookies"] is None
    downloader.add_torrent.assert_not_called()

    failure_key, = store["download_failures"]
    assert len(failure_key) == 64
    store["download_failures"][failure_key] = 0
    response.content = TORRENT_BYTES
    assert plugin._BrushFlow__download(torrent) == TORRENT_HASH
    assert downloader.add_torrent.call_args.kwargs["content"] == TORRENT_BYTES


def test_ratio_uses_actual_completion_instead_of_transfer_counters(monkeypatch):
    task = SimpleNamespace(
        del_no_free=False, seed_ratio=1, seed_time=None, seed_size=None,
        download_time=None, seed_avgspeed=None, seed_inactivetime=None,
    )
    plugin = object.__new__(BrushFlow)
    monkeypatch.setattr(plugin, "_get_task_config", lambda: task)
    evaluate = plugin._BrushFlow__evaluate_conditions_for_delete

    assert evaluate({"progress": 0.5, "total_size": 100, "downloaded": 500, "ratio": 8}, {})[0] is False
    assert evaluate({"progress": None, "total_size": 100, "downloaded": 500, "ratio": 8}, {})[0] is False
    assert evaluate({"progress": 1, "total_size": 100, "downloaded": 0, "ratio": 8}, {})[0] is True
    assert evaluate({"total_size": 100, "downloaded": 100, "ratio": 8}, {})[0] is True


def test_proxy_fallback_never_queries_all_or_deletes_foreign_torrents(monkeypatch):
    plugin = object.__new__(BrushFlow)
    task = SimpleNamespace(proxy_delete=True, delete_size_range="1", name="test")
    monkeypatch.setattr(plugin, "_get_task_config", lambda: task)
    downloader = Mock()
    monkeypatch.setattr(BrushFlow, "service_info", property(lambda self: SimpleNamespace(instance=downloader)))
    monkeypatch.setattr(plugin, "_BrushFlow__get_hash", lambda info: info["hash"])
    monkeypatch.setattr(plugin, "_BrushFlow__get_torrent_info", lambda info: info)
    monkeypatch.setattr(plugin, "_BrushFlow__calculate_seeding_torrents_size", lambda tasks: 2 * GIB)
    monkeypatch.setattr(plugin, "_BrushFlow__delete_torrent_for_evaluate_proxy_pre_conditions", lambda *args: [])
    monkeypatch.setattr(plugin, "_BrushFlow__delete_torrent_for_evaluate_conditions", lambda *args, **kw: [])
    monkeypatch.setattr(plugin, "_BrushFlow__send_delete_message", Mock())

    hnr = {"hash": "hnr", "progress": 1, "total_size": GIB}
    owned = {"hash": "owned", "progress": 1, "total_size": GIB}
    foreign = {"hash": "foreign", "progress": 1, "total_size": GIB, "seeding_time": 7200}
    select = plugin._BrushFlow__delete_torrent_for_proxy

    assert select([hnr], {"hnr": {"hit_and_run": True}}) == []
    downloader.get_completed_torrents.assert_not_called()

    downloader.get_completed_torrents.return_value = [foreign, owned, owned]
    assert select([hnr, owned], {"hnr": {"hit_and_run": True}, "owned": {}}) == ["owned"]
    downloader.get_completed_torrents.assert_called_once_with(ids=["owned"])


def test_transmission_progress_and_transfer_counters_are_independent(monkeypatch):
    plugin = object.__new__(BrushFlow)
    service = SimpleNamespace(type="transmission")
    monkeypatch.setattr(BrushFlow, "service_info", property(lambda self: service))
    helper = SimpleNamespace(is_downloader=lambda name, *, service: name == service.type)
    monkeypatch.setattr(brushflow, "DownloaderHelper", lambda: helper)
    torrent = SimpleNamespace(progress=100.0, total_size=100, downloaded_ever=0, uploaded_ever=40)
    info = plugin._BrushFlow__get_torrent_info(torrent)
    assert info["progress"] == 1
    assert info["downloaded"] == 0
    assert info["uploaded"] == 40
    assert plugin._torrent_complete(info) is True


def test_global_proxy_fallback_does_not_bypass_hr_requirements():
    task = SimpleNamespace(id="A")
    protected = {
        "task": task, "downloader_name": "test", "torrent_hash": "protected",
        "proxy_delete": True, "completed": True, "hit_and_run": True,
        "seeding_time": 7200, "size": GIB,
    }
    ordinary = dict(protected, torrent_hash="ordinary", hit_and_run=False, seeding_time=1)
    picked, remaining, triggered = BrushFlow._select_global_dynamic_deletions(
        [protected, ordinary], 2 * GIB, GIB, 2 * GIB
    )
    assert triggered and remaining == GIB
    assert [entry["torrent_hash"] for entry in picked] == ["ordinary"]
