"""下载器替身和本地小文件覆盖交接、疑似手删、共享保护及故障分支。"""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.plugins.subscribeassistantenhanced.cleanup.subscription import SubscriptionCleanup
from app.plugins.subscribeassistantenhanced.download.cleanup import TorrentCleanup
from app.plugins.subscribeassistantenhanced.download.monitor import DownloadMonitor
from app.plugins.subscribeassistantenhanced.download.ownership import Ownership
from app.plugins.subscribeassistantenhanced.download.torrent import TorrentInfo


TID = "f" * 40


@pytest.fixture
def scope(tmp_path):
    path = tmp_path / "S01E01.mkv"
    path.write_bytes(b"data")
    row = dict(hash=TID, progress=1, tags=["转移做种"], state=6, files=[
        dict(name=path.name, size=4, selected=True, complete=True, path=str(path)),
        dict(name="S01E02.mkv", size=3, selected=False, complete=False, path="/unselected")])
    snapshots = {"BitX": row, "TR": {}, "Flow": {}}
    histories = []
    service = Ownership(["BitX", "TR", "Flow"], "TR",
                        lambda name, tid: snapshots[name], lambda tid: histories, review_only=False)
    store = {}
    def update(key, func):
        store[key] = func(store.get(key, {}))

    sub = SimpleNamespace(id=11, name="测试", type="电视剧", season=1, best_version=1)
    monitor = DownloadMonitor(
        lambda k: store.get(k, {}), update,
        fetch_fn=Mock(return_value=None), present_fn=Mock(return_value=False),
        ownership=service, subscribe_oper=SimpleNamespace(get=lambda _: sub))
    monitor.on_download(11, TID, downloader="BitX", episodes=[1], enclosure="resource")
    snapshots["BitX"] = {}
    cleanup = TorrentCleanup(
        priority_manager=Mock(), clear_download_pending_fn=monitor.clear_download_pending,
        task_data_update=update, task_data_read=lambda k: store.get(k, {}),
        deletes_store=Mock(), delete_torrent_fn=Mock(), search_fn=Mock(), ownership=service)
    return SimpleNamespace(
        path=path, row=row, snapshots=snapshots, histories=histories,
        monitor=monitor, cleanup=cleanup, store=store, service=service, sub=sub)


def check(t, times=2):
    for _ in range(times):
        t.monitor.run_timeout_check(t.cleanup)


def unchanged(t):
    t.cleanup._delete_torrent.assert_not_called()
    t.cleanup._search.assert_not_called()
    t.cleanup._deletes.save.assert_not_called()
    t.cleanup._priority.rollback_torrent.assert_not_called()
    t.cleanup._priority.rollback.assert_not_called()
    assert t.path.read_bytes() == b"data"


def test_successful_transfer_releases_pending_without_rollback(scope):
    t = scope
    t.snapshots["TR"] = t.row
    check(t, 1)
    assert TID in t.store["torrents"]
    check(t, 2)
    assert TID not in t.store["torrents"]
    assert not t.monitor.has_active_downloads(11)
    assert "已接管" in t.service.results[TID]
    unchanged(t)


@pytest.mark.parametrize("reason", [
    "offline", "flow_only", "paused", "verifying", "waiting_announce", "wrong_hash",
    "selection", "pieces", "path", "size", "unknown_selection", "error", "missing_history",
    "failed_history", "wrong_episode", "old_task", "missing_dest", "source_reappears"])
def test_uncertain_transfer_or_library_keeps_monitor_and_score(scope, reason):
    t = scope
    t.snapshots["TR"] = t.row
    if reason == "offline":
        t.snapshots["Flow"] = None
    elif reason == "flow_only":
        t.snapshots.update(TR={}, Flow=t.row)
    elif reason == "paused":
        t.row["state"] = 0
    elif reason == "verifying":
        t.row["state"] = 2
    elif reason == "waiting_announce":
        t.row["tags"].append("转移待上报")
    elif reason == "wrong_hash":
        t.row["hash"] = "0" * 40
    elif reason == "selection":
        t.row["files"][0]["selected"] = False
    elif reason == "pieces":
        t.row["files"][0]["complete"] = False
    elif reason == "path":
        t.row["files"][0]["path"] = str(t.path.with_suffix(".part"))
    elif reason == "size":
        t.row["files"][0]["size"] = 3
    elif reason == "unknown_selection":
        del t.store["torrents"][TID]["source_selection"]
    elif reason == "error":
        t.service.lookup = Mock(side_effect=TimeoutError("sensitive-token"))
    elif reason == "missing_history":
        t.service.history = Mock(return_value=None)
    elif reason == "source_reappears":
        t.snapshots["BitX"] = t.row
    else:
        t.snapshots["TR"] = {}
        t.histories.append(dict(status=reason != "failed_history", episodes="E02" if reason == "wrong_episode" else "E01",
                                download_hash="z" if reason == "old_task" else TID,
                                dest=str(t.path) if reason != "missing_dest" else "/missing/file"))
    check(t, 5)
    assert TID in t.store["torrents"]
    assert t.store["torrents"][TID]["missing_count"] == 2
    assert t.monitor.has_active_downloads(11)
    assert "sensitive-token" not in str(t.service.results)
    unchanged(t)


def test_existing_library_prevents_rollback(scope):
    t = scope
    t.histories.append(dict(status=True, download_hash=TID, episodes="E01-E02", dest=str(t.path)))
    check(t)
    assert TID not in t.store["torrents"]
    assert "入库" in t.service.results[TID]
    unchanged(t)


def test_manual_removal_requires_consecutive_misses_and_fresh_recheck(scope):
    t = scope
    t.monitor._present_fn.side_effect = [False, None, False, False]
    check(t, 3)
    unchanged(t)
    check(t, 1)
    t.cleanup._search.assert_called_once_with(t.sub)
    t.cleanup._priority.rollback_torrent.assert_called_once_with(t.sub, "resource")
    t.cleanup._deletes.save.assert_called_once()
    t.cleanup._delete_torrent.assert_not_called()
    assert TID not in t.store["torrents"]


def test_preview_only_keeps_suspected_manual_task(scope):
    t = scope
    t.service.review_only = True
    check(t, 3)
    assert "疑似手删" in t.service.results[TID]
    assert TID in t.store["torrents"]
    unchanged(t)


def test_second_check_before_rollback_prevents_stale_decision(scope):
    t = scope
    t.service.history = Mock(side_effect=[[], None])
    check(t)
    assert TID in t.store["torrents"]
    unchanged(t)


@pytest.mark.parametrize("reason", ["delete_tracker", "timeout"])
def test_automatic_cleanup_disabled_for_shared_or_unknown_source(scope, reason):
    t = scope
    t.monitor._fetch_fn.return_value = TorrentInfo(hash=TID, progress=0.2, tags=[])
    t.monitor.check_torrent = Mock(return_value=reason)
    check(t, 1)
    t.cleanup.handle_torrent_deleted(t.sub, TID, reason=reason, downloader="BitX")
    assert TID in t.store["torrents"]
    unchanged(t)


@pytest.mark.parametrize("failure", [None, False, TimeoutError()])
def test_failed_removal_does_not_trigger_downstream_cleanup(scope, failure):
    t = scope
    t.cleanup._ownership = None
    if isinstance(failure, Exception):
        t.cleanup._delete_torrent.side_effect = failure
    else:
        t.cleanup._delete_torrent.return_value = failure
    assert not t.cleanup.handle_torrent_deleted(t.sub, TID, downloader="BitX")
    t.cleanup._search.assert_not_called()
    t.cleanup._priority.rollback_torrent.assert_not_called()
    t.cleanup._deletes.save.assert_not_called()
    assert TID in t.store["torrents"]


def test_legacy_subscription_cleanup_preview_blocks_all_four_entrypoints():
    callbacks = Mock()
    guard = SubscriptionCleanup(preview_only=True, task_data_update=callbacks.update,
                                delete_media_file_fn=callbacks.delete_file, delete_history_fn=callbacks.delete_record,
                                send_download_file_deleted_fn=callbacks.event, cleanup_history_type="all")
    assert guard.handle_resource_download_history_clear(None) is True
    assert guard.handle_history_clear(None) is False
    guard.clear_transfer_src_histories(None, [{}])
    assert guard.clear_transfer_dest_histories({"histories": [{}]}) is False
    assert not callbacks.mock_calls
