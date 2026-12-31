"""用临时种子和本地下载器替身验证 qBittorrent 到 Transmission 的选集迁移。"""

from hashlib import sha1
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, create_autospec

import pytest
from bencode import bdecode, bencode
from qbittorrentapi.torrents import TorrentInfoList
from transmission_rpc import Client, Torrent

from app.plugins import torrenttransfer
from app.plugins.torrenttransfer import handoff


@pytest.fixture
def transfer(tmp_path, monkeypatch, request):
    # 大小相同的分集不能只按长度匹配。qB 回传的列表顺序也不决定 TR 文件编号。
    root, names = getattr(request, "param", ("剧集", ["01.mkv", "02.mkv", "03.mkv"]))
    info = {
        "name": root,
        "files": [{"path": [name], "length": 100} for name in names],
        "piece length": 16384,
        "pieces": b"x" * 20,
    }
    tid = sha1(bencode(info)).hexdigest()
    content = bencode({"announce": "https://tracker.invalid/announce", "info": info})
    (tmp_path / f"{tid}.torrent").write_bytes(content)
    qb, tr = Mock(), Mock()
    tracker = "https://tracker.invalid/announce"
    qb.qbc.torrents_trackers.return_value = [{"tier": -1}, {"tier": 0, "url": tracker}]
    (tmp_path / "TV" / root).mkdir(parents=True)
    for name in names:
        (tmp_path / "TV" / root / name).write_bytes(b"x" * 100)
    monkeypatch.setattr(handoff, "time", lambda: 1700000000)
    qb.get_completed_torrents.return_value = [{
        "hash": tid, "save_path": "/data/TV", "tags": "PT, 已整理, 免考", "category": "国产剧",
        "state": "stalledUP", "amount_left": 0, "added_on": 1600000000,
        "force_start": False, "upspeed": 0, "dlspeed": 0, "num_leechs": 0,
        "size": 100, "total_size": len(names) * 100, "progress": 1.0,
    }]
    files = [
        {"index": i, "name": f"{root}/{name}", "size": 100, "priority": 7 if i == 0 else 0,
         "progress": 1.0 if i == 0 else 0.0}
        for i, name in enumerate(names)
    ]
    qb.get_files.return_value = files
    qb.get_torrents.side_effect = lambda ids: (
        [t for t in qb.get_completed_torrents.return_value if ids is None or t["hash"] in ids], False
    )
    source = qb.get_completed_torrents.return_value[0]
    def pause(ids):
        assert ids == [tid]
        source["state"] = "stoppedUP"
        return True

    def resume(ids):
        assert ids == [tid] and target["status"] == 0
        source["state"] = "stalledUP"
        return True

    def delete(ids, delete_file):
        assert ids == [tid] and delete_file is False
        assert target["status"] == 6
        qb.get_completed_torrents.return_value.remove(source)
        return True

    qb.stop_torrents.side_effect = pause
    qb.start_torrents.side_effect = resume
    qb.delete_torrents.side_effect = delete
    qb.qbc.torrents_add_tags.side_effect = lambda torrent_hashes, tags: source.update(
        tags=source["tags"] + ", " + tags)
    qb.qbc.torrents_remove_tags.side_effect = lambda torrent_hashes, tags: source.update(
        tags=", ".join(sorted(handoff._tag(source["tags"]) - {tags})))

    tr.trc = create_autospec(Client, instance=True)
    tr.trc.get_session.return_value = SimpleNamespace(incomplete_dir_enabled=False)
    target = {
        "id": 12, "hashString": tid, "downloadDir": "/media/TV",
        "labels": [], "addedDate": 1699999999,
        "trackerStats": [{"tier": 0, "announce": tracker, "lastAnnounceTime": 0}],
        "status": 0, "error": 0, "percentDone": 1.0, "leftUntilDone": 0, "haveUnchecked": 0,
        "startDate": 0, "downloadedEver": 0, "haveValid": 100,
        "files": [{"name": f"{root}/{name}", "length": 100, "bytesCompleted": 100 if i == 0 else 0}
                  for i, name in enumerate(names)],
        "fileStats": [{"wanted": i == 0} for i in range(len(names))],
    }
    def add(**kwargs):
        target["labels"] = kwargs["labels"]
        return Torrent(fields=target)
    tr.add_torrent.side_effect = tr.trc.add_torrent.side_effect = add
    tr.trc.change_torrent.side_effect = lambda ids, labels: target.update(labels=labels)
    tr.stop_torrents.side_effect = lambda ids: target.update(status=0) or True

    def start_torrents(ids):
        assert ids == [tid]
        assert source["state"] == "stoppedUP"
        target["status"] = 6
        target["trackerStats"][0].update(lastAnnounceTime=1700000000, lastAnnounceSucceeded=True)
        return True

    tr.start_torrents.side_effect = start_torrents

    def get_torrent(torrent_id, arguments):
        # 客户端在 RPC 请求中自动附加 id、hashString。
        assert torrent_id == tid
        fields = set(arguments) | {"id", "hashString"}
        return Torrent(fields={key: target[key] for key in fields if key in target})

    tr.trc.get_torrent.side_effect = get_torrent
    tr.get_torrents.side_effect = lambda ids: (
        [Torrent(fields=target)] if tr.add_torrent.called or tr.trc.add_torrent.called else [], False
    )
    tr.trc.get_torrents.side_effect = lambda ids, arguments: tr.get_torrents(ids=ids)[0]
    plugin = object.__new__(torrenttransfer.TorrentTransfer)
    plugin._fromdownloader, plugin._todownloader = "qb", "tr"
    plugin._frompath, plugin._topath = "/data", "/media"
    plugin._fromtorrentpath = plugin._local_root = str(tmp_path)
    plugin._includelabels = "已整理"
    plugin._preview_only = False
    plugin._autostart = plugin._deletesource = plugin._deleteduplicate = True
    plugin._remainoldcat = True
    plugin._torrent_tags = ["转移做种"]
    plugin._event = Event()
    plugin._recheck_torrents = {}
    plugin.save_data = Mock()
    services = {
        "qb": SimpleNamespace(name="qb", type="qbittorrent", instance=qb),
        "tr": SimpleNamespace(name="tr", type="transmission", instance=tr),
    }
    plugin.service_info = services.get
    helper = Mock()
    helper.is_downloader.side_effect = lambda kind, service: kind == service.type
    monkeypatch.setattr(torrenttransfer, "DownloaderHelper", lambda: helper)
    return SimpleNamespace(plugin=plugin, qb=qb, tr=tr, tid=tid, files=files, target=target, source=source)


@pytest.mark.parametrize(("autostart", "delete_source"), [(True, True), (False, True), (True, False)])
def test_partial_selection_applied_before_verifying_and_deleting(transfer, autostart, delete_source):
    t = transfer
    t.plugin._autostart, t.plugin._deletesource = autostart, delete_source
    t.files.reverse()
    t.target["status"] = 2
    t.plugin.transfer()
    t.tr.trc.add_torrent.assert_called_once()
    args = t.tr.trc.add_torrent.call_args.kwargs
    assert args["files_unwanted"] == [1, 2]
    assert args["paused"] is True
    assert args["download_dir"] == "/media/TV"
    assert args["labels"][:3] == ["转移做种", "分类/国产剧", "转移校验中"]
    assert args["labels"][3].startswith(handoff.MARK)
    t.tr.add_torrent.assert_not_called()
    for _ in range(2):
        t.tr.trc.get_torrent.reset_mock()
        t.plugin.check_recheck()
        t.tr.trc.get_torrent.assert_not_called()
        assert "files" not in t.tr.trc.get_torrents.call_args.kwargs["arguments"]
    t.tr.start_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()

    t.target["status"] = 0
    t.plugin.check_recheck()
    if autostart:
        t.tr.start_torrents.assert_called_once_with(ids=[t.tid])
    else:
        t.tr.start_torrents.assert_not_called()
    if delete_source and autostart:
        t.qb.delete_torrents.assert_called_once_with(ids=[t.tid], delete_file=False)
    else:
        t.qb.delete_torrents.assert_not_called()
    if autostart:
        record = t.plugin.save_data.call_args.kwargs["value"]
        assert record["to_download_id"] == t.tid
        assert record["created_target"] is True
        assert record["source_added_at"] == t.source["added_on"]
        assert record["target_added_at"] == t.target["addedDate"]
        assert t.target["labels"] == ["分类/国产剧", "转移做种"]
        if not delete_source:
            assert handoff.PAUSED not in t.source["tags"]
    else:
        t.qb.stop_torrents.assert_not_called()
        t.plugin.save_data.assert_not_called()


@pytest.mark.parametrize("problem", ["missing", "renamed", "size", "priority", "rpc", "incomplete", "progress", "none"])
def test_unsafe_source_cannot_fall_back_to_all_files(transfer, problem):
    t = transfer
    if problem == "missing":
        t.files.pop()
    elif problem == "renamed":
        t.files[0]["name"] = "剧集/02.mkv"
    elif problem == "size":
        t.files[0]["size"] += 1
    elif problem == "priority":
        del t.files[1]["priority"]
    elif problem == "incomplete":
        t.files[0]["progress"] = 0.9
    elif problem == "progress":
        del t.files[0]["progress"]
    elif problem == "none":
        t.files[0]["priority"] = 0
    else:
        t.qb.get_files.side_effect = TimeoutError()
    t.plugin.transfer()
    t.tr.trc.add_torrent.assert_not_called()
    t.tr.add_torrent.assert_not_called()
    t.qb.delete_torrents.assert_not_called()


@pytest.mark.parametrize("problem", [
    "extra_wanted", "wrong_path", "missing_piece", "unchecked", "missing_unchecked", "error", "rpc",
])
def test_unverified_target_keeps_source_even_on_next_transfer(transfer, problem):
    t = transfer
    if problem == "extra_wanted":
        t.target["fileStats"][1]["wanted"] = True
    elif problem == "wrong_path":
        t.target["downloadDir"] = "/unrelated"
    elif problem == "missing_piece":
        t.target["files"][0]["bytesCompleted"] -= 1
    elif problem == "unchecked":
        t.target["haveUnchecked"] = 1
    elif problem == "missing_unchecked":
        del t.target["haveUnchecked"]
    elif problem == "error":
        t.target["error"] = 3
    else:
        t.tr.trc.get_torrent.side_effect = TimeoutError()
    t.plugin.transfer()
    # 下一周期会看到同一哈希，删除重复任务的设置也不能绕过选集校验。
    t.plugin.transfer()
    t.tr.trc.add_torrent.assert_called_once()
    t.tr.start_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()


def test_changed_source_while_verifying_is_kept(transfer):
    t = transfer
    t.target["status"] = 2
    t.plugin.transfer()
    t.files[1]["priority"] = 1
    t.target["status"] = 0
    t.plugin.check_recheck()
    t.tr.start_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()


def test_existing_target_with_different_selection_is_untouched(transfer):
    t = transfer
    t.target["status"] = 6
    t.target["fileStats"] = [{"wanted": True}] * 3
    t.tr.get_torrents.side_effect = lambda ids: ([Torrent(fields=t.target)], False)
    t.plugin.transfer()
    t.tr.trc.add_torrent.assert_not_called()
    t.tr.add_torrent.assert_not_called()
    t.tr.trc.change_torrent.assert_not_called()
    t.tr.start_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()


def test_matching_duplicate_can_be_removed_without_touching_files(transfer):
    t = transfer
    t.target["status"] = 6
    t.tr.get_torrents.side_effect = lambda ids: ([Torrent(fields=t.target)], False)
    t.plugin.transfer()
    t.tr.trc.add_torrent.assert_not_called()
    t.tr.start_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()
    t.target["trackerStats"][0].update(lastAnnounceTime=1700000001, lastAnnounceSucceeded=True)
    t.plugin.transfer()
    t.qb.delete_torrents.assert_called_once_with(ids=[t.tid], delete_file=False)
    t.tr.trc.change_torrent.assert_not_called()


def _observe_duplicate(t):
    t.target["status"] = 6
    t.tr.get_torrents.side_effect = lambda ids: ([Torrent(fields=t.target)], False)
    t.plugin.transfer()
    assert t.tid in t.plugin._duplicates
    t.target["trackerStats"][0].update(lastAnnounceTime=1700000001, lastAnnounceSucceeded=True)


@pytest.mark.parametrize("change", [
    {"state": "uploading"}, {"state": "forcedUP"}, {"state": "queuedUP"},
    {"force_start": True}, {"upspeed": 1024}, {"dlspeed": 1}, {"num_leechs": 1},
    {"tags": "已整理, 免考, 转移待核对"}, {"tags": "已整理, 免考, H&R"},
])
def test_duplicate_active_or_protected_at_last_read_keeps_source(transfer, change):
    t = transfer
    _observe_duplicate(t)
    t.qb.get_torrents.side_effect = lambda ids: ([dict(t.source, **change)], False)
    t.plugin.transfer()
    t.qb.delete_torrents.assert_not_called()
    t.qb.stop_torrents.assert_not_called()
    t.tr.trc.change_torrent.assert_not_called()
    t.plugin.save_data.assert_not_called()


@pytest.mark.parametrize("tag", ["H&R", "H&R待核验", "待恢复", "转移已暂停"])
def test_duplicate_independent_mode_still_honors_target_protection(transfer, tag):
    t = transfer
    _observe_duplicate(t)
    t.target["labels"] = [tag]
    t.plugin.transfer()
    t.qb.delete_torrents.assert_not_called()


@pytest.mark.parametrize("fault", [
    "ok", "source_expired", "target_expired", "target_denied", "target_stale",
    "target_unknown", "invalid_until", "missing_site", "wrong_site", "missing_tags", "new_protection",
])
def test_duplicate_binds_both_hr_verdicts_to_site_and_rechecks_before_removal(transfer, monkeypatch, fault):
    t = transfer
    t.plugin._require_hr = True
    t.source["tags"] = "已整理, PT"
    t.target["labels"] = ["自定义标签"]
    calls = []

    def hr(method, *args):
        final = len(calls) >= 4
        if method == "protection_tags":
            if final and fault == "missing_tags":
                return None
            return ["自定义标签" if final and fault == "new_protection" else "保护标签"]
        if method == "tracker_site":
            assert args == (["tracker.invalid"],)
            if final and fault == "missing_site":
                return None
            return 8 if final and fault == "wrong_site" else 7
        assert method == "assessment"
        calls.append(args)
        src = args[0] == "qb"
        result = dict(state="clear" if src else "released", fresh=True, can_transfer=True,
                      can_reclaim=False, valid_until=1700000900)
        if final:
            if fault == ("source_expired" if src else "target_expired"):
                result["valid_until"] = 1700000000
            if not src:
                result.update({
                    "target_denied": {"can_transfer": False}, "target_stale": {"fresh": False},
                    "target_unknown": {"state": "unknown"}, "invalid_until": {"valid_until": float("nan")},
                }.get(fault, {}))
        return result

    monkeypatch.setattr(handoff, "_hr", hr)
    _observe_duplicate(t)
    t.plugin.transfer()
    expected = [("qb", t.tid, t.source["added_on"], [7]), ("tr", t.tid, t.target["addedDate"], [7])]
    assert calls[:4] == expected * 2
    if fault == "ok":
        assert calls == expected * 3
        t.qb.delete_torrents.assert_called_once_with(ids=[t.tid], delete_file=False)
        record = t.plugin.save_data.call_args.kwargs["value"]
        assert record["created_target"] is False
        assert record["source_added_at"] == t.source["added_on"]
        assert record["target_added_at"] == t.target["addedDate"]
    else:
        t.qb.delete_torrents.assert_not_called()
        t.plugin.save_data.assert_not_called()
    t.tr.trc.change_torrent.assert_not_called()
    t.tr.start_torrents.assert_not_called()
    t.qb.stop_torrents.assert_not_called()


@pytest.mark.parametrize("first", ["success", "timeout", "rejected"])
def test_duplicate_attempt_consumes_one_slot_even_if_unconfirmed(transfer, first):
    t = transfer
    t.plugin._batch_size = 1
    other = "a" * 40
    t.qb.get_completed_torrents.return_value.append(dict(t.source, hash=other))
    t.target["status"] = 6
    targets = {h: dict(t.target, hashString=h) for h in (t.tid, other)}
    t.tr.trc.get_torrents.side_effect = lambda ids, arguments: [Torrent(fields=v) for v in targets.values()]
    t.tr.trc.get_torrent.side_effect = lambda tid, arguments: Torrent(fields=targets[tid])
    t.plugin.transfer()
    assert set(t.plugin._duplicates) == set(targets)
    t.target["trackerStats"][0].update(lastAnnounceTime=1700000001, lastAnnounceSucceeded=True)
    if first == "timeout":
        t.qb.delete_torrents.side_effect = TimeoutError()
    elif first == "rejected":
        t.qb.delete_torrents.side_effect = lambda **kwargs: False
    t.plugin.transfer()
    t.qb.delete_torrents.assert_called_once_with(ids=[t.tid], delete_file=False)
    assert "本批上限" in t.plugin._results[other]["reason"]
    assert t.plugin.save_data.call_count == int(first == "success")


@pytest.mark.parametrize("new_first", [True, False])
def test_new_handoff_and_duplicate_share_batch(transfer, new_first):
    t = transfer
    t.plugin._batch_size = 1
    other = "a" * 40
    sources = t.qb.get_completed_torrents.return_value
    sources[:] = [dict(t.source, hash=other)]
    old = dict(t.target, hashString=other, status=6)
    t.tr.trc.get_torrents.side_effect = lambda ids, arguments: [Torrent(fields=old)]
    t.tr.trc.get_torrent.side_effect = lambda tid, arguments: Torrent(fields=old if tid == other else t.target)
    t.plugin.transfer()
    assert other in t.plugin._duplicates
    old["trackerStats"][0].update(lastAnnounceTime=1700000001, lastAnnounceSucceeded=True)
    sources.insert(0 if new_first else 1, t.source)
    t.target["status"] = 2
    t.qb.delete_torrents.side_effect = lambda ids, delete_file: sources.pop(0) is not None
    t.plugin.transfer()
    if new_first:
        t.tr.trc.add_torrent.assert_called_once()
        t.qb.delete_torrents.assert_not_called()
        assert "本批上限" in t.plugin._results[other]["reason"]
    else:
        t.qb.delete_torrents.assert_called_once_with(ids=[other], delete_file=False)
        t.tr.trc.add_torrent.assert_not_called()
        assert "本批上限" in t.plugin._results[t.tid]["reason"]


def test_target_query_error_is_not_an_empty_result(transfer):
    t = transfer
    t.tr.get_torrents.side_effect = lambda ids: ([], True)
    t.plugin.transfer()
    t.tr.trc.add_torrent.assert_not_called()
    t.tr.add_torrent.assert_not_called()
    t.qb.delete_torrents.assert_not_called()


def test_wrong_torrent_file_does_not_block_the_next_task(transfer, tmp_path):
    t = transfer
    unrelated = "a" * 40
    (tmp_path / f"{unrelated}.torrent").write_bytes((tmp_path / f"{t.tid}.torrent").read_bytes())
    tasks = t.qb.get_completed_torrents.return_value
    tasks.insert(0, dict(tasks[0], hash=unrelated))
    t.plugin.transfer()
    t.tr.trc.add_torrent.assert_called_once()
    t.tr.start_torrents.assert_called_once_with(ids=[t.tid])
    t.qb.delete_torrents.assert_called_once_with(ids=[t.tid], delete_file=False)


def test_add_error_never_retries_with_all_files(transfer):
    t = transfer
    t.tr.trc.add_torrent.side_effect = TimeoutError()
    t.plugin.transfer()
    t.tr.trc.add_torrent.assert_called_once()
    t.tr.add_torrent.assert_not_called()
    t.qb.delete_torrents.assert_not_called()
    t.plugin.save_data.assert_not_called()


def test_tracker_recovery_keeps_selection_and_original_torrent(transfer, tmp_path):
    t = transfer
    path = tmp_path / f"{t.tid}.torrent"
    metadata = bdecode(path.read_bytes())
    metadata.pop("announce")
    path.write_bytes(bencode(metadata))
    trackers = [["https://a.invalid/announce"], ["https://b.invalid/announce"]]
    (tmp_path / f"{t.tid}.fastresume").write_bytes(bencode({"trackers": trackers}))
    t.qb.qbc.torrents_trackers.return_value = [{"url": tier[0]} for tier in trackers]
    t.target["trackerStats"] = [{"tier": i, "announce": tier[0]} for i, tier in enumerate(trackers)]
    t.plugin.transfer()
    args = t.tr.trc.add_torrent.call_args.kwargs
    uploaded = bdecode(args["torrent"])
    assert uploaded["announce"] == trackers[0][0]
    assert uploaded["announce-list"] == trackers
    assert uploaded["info"] == metadata["info"]
    assert args["files_unwanted"] == [1, 2]
    assert path.read_bytes() == bencode(metadata)


@pytest.mark.parametrize("acknowledged", [False, True])
def test_start_failure_cannot_trigger_duplicate_deletion_next_cycle(transfer, acknowledged):
    t = transfer
    t.tr.start_torrents.side_effect = None
    t.tr.start_torrents.return_value = acknowledged
    t.plugin.transfer()
    t.plugin.transfer()
    t.tr.start_torrents.assert_called_once_with(ids=[t.tid])
    t.qb.delete_torrents.assert_not_called()
    t.plugin.save_data.assert_not_called()


@pytest.mark.parametrize("change", [
    {"tags": "PT, 勿删"}, {"save_path": "/data/new"}, {"category": "保留"}, {"progress": 0.5},
])
def test_source_changes_during_verification_prevent_handoff(transfer, change):
    t = transfer
    t.target["status"] = 2
    t.plugin.transfer()
    t.qb.get_completed_torrents.return_value[0].update(change)
    t.target["status"] = 0
    t.plugin.check_recheck()
    t.tr.start_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()
    t.plugin.save_data.assert_not_called()


def test_full_selection_uses_normal_downloader(transfer):
    t = transfer
    t.qb.get_completed_torrents.return_value[0]["size"] = 300
    for i, file in enumerate(t.files):
        file.update(priority=1, progress=1.0)
        t.target["fileStats"][i]["wanted"] = True
        t.target["files"][i]["bytesCompleted"] = 100
    t.plugin.transfer()
    t.tr.trc.add_torrent.assert_not_called()
    t.tr.add_torrent.assert_called_once()
    assert t.tr.add_torrent.call_args.kwargs["is_paused"] is True
    t.qb.delete_torrents.assert_called_once_with(ids=[t.tid], delete_file=False)


@pytest.mark.parametrize("transfer", [("电影 ", ["正片.mkv"]), (" 电影", ["正片.mkv"]), ("电影", [" 正片.mkv "])], indirect=True)
def test_literal_spaces_survive_verified_handoff(transfer, tmp_path):
    """即使只有一个视频，种子的顶层目录也属于路径和哈希的一部分。"""
    t = transfer
    path = tmp_path / "TV" / t.files[0]["name"]
    inode = path.stat().st_ino
    t.plugin.transfer()
    added = t.tr.add_torrent.call_args.kwargs
    assert added["is_paused"] is True
    assert added["content"] == (tmp_path / f"{t.tid}.torrent").read_bytes()
    t.tr.start_torrents.assert_called_once_with(ids=[t.tid])
    t.qb.delete_torrents.assert_called_once_with(ids=[t.tid], delete_file=False)
    assert path.stat().st_ino == inode


@pytest.mark.parametrize("transfer", [("电影 ", ["正片.mkv"])], indirect=True)
@pytest.mark.parametrize("change", ["source_trimmed", "target_trimmed", "target_hardlink", "replaced"])
def test_space_alias_is_not_a_verified_path(transfer, tmp_path, change):
    t = transfer
    path = tmp_path / "TV" / t.files[0]["name"]
    alias = tmp_path / "TV" / "电影" / path.name
    alias.parent.mkdir()
    if change == "target_hardlink":
        alias.hardlink_to(path)
    else:
        alias.write_bytes(b"y" * 100)
    if change == "source_trimmed":
        t.files[0]["name"] = "电影/正片.mkv"
    elif change == "replaced":
        t.target["status"] = 2
        t.plugin.transfer()
        alias.replace(path)
        t.target["status"] = 0
    else:
        t.target["files"][0]["name"] = "电影/正片.mkv"
    t.plugin.transfer()
    if change == "source_trimmed":
        t.tr.add_torrent.assert_not_called()
    t.qb.stop_torrents.assert_not_called()
    t.tr.start_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()


def _restart(t):
    """模拟插件重载，只有原配置和下载器上的原生标签得以保留。"""
    old = t.plugin
    t.plugin = object.__new__(torrenttransfer.TorrentTransfer)
    for option in ["_fromdownloader", "_todownloader", "_fromtorrentpath", "_frompath", "_topath",
                   "_local_root", "_includelabels", "_preview_only", "_autostart", "_deletesource",
                   "_deleteduplicate", "_remainoldcat", "_remainoldtag", "_preserve_tag_names",
                   "_torrent_tags", "service_info", "_require_hr"]:
        setattr(t.plugin, option, getattr(old, option))
    t.plugin._event = Event()
    t.plugin.save_data = Mock()


def _full(t):
    t.source["size"] = 300
    for i, file in enumerate(t.files):
        file.update(priority=1, progress=1.0)
        t.target["fileStats"][i]["wanted"] = True
        t.target["files"][i]["bytesCompleted"] = 100


def _wait(t):
    def start(ids):
        assert t.source["state"] == "stoppedUP"
        t.target["status"] = 6
        return True
    t.tr.start_torrents.side_effect = start
    t.plugin.transfer()
    assert handoff.ANNOUNCE in t.target["labels"]
    assert handoff.PAUSED in t.source["tags"]
    t.qb.delete_torrents.assert_not_called()


@pytest.mark.parametrize("full", [True, False])
def test_restart_during_verify_waits_for_new_receipt(transfer, full):
    t = transfer
    if full:
        _full(t)
    t.target["status"] = 2
    t.plugin.transfer()
    t.qb.stop_torrents.assert_not_called()
    _restart(t)
    t.plugin.check_recheck()
    t.tr.start_torrents.assert_not_called()
    t.target["status"] = 0
    t.target["trackerStats"][0].update(lastAnnounceTime=1700000000, lastAnnounceSucceeded=True)
    t.plugin.check_recheck()
    t.qb.delete_torrents.assert_not_called()
    assert handoff.ANNOUNCE in t.target["labels"]
    _restart(t)
    t.plugin.check_recheck()
    t.qb.delete_torrents.assert_not_called()
    t.target["trackerStats"][0]["lastAnnounceTime"] += 1
    t.plugin.check_recheck()
    t.qb.delete_torrents.assert_called_once_with(ids=[t.tid], delete_file=False)
    assert t.qb.get_completed_torrents.return_value == []
    assert t.target["labels"] == ["分类/国产剧", "转移做种"]
    t.tr.start_torrents.assert_called_once()
    t.qb.stop_torrents.assert_called_once()


@pytest.mark.parametrize("full", [True, False])
def test_target_rejection_stops_target_first_and_restores_source(transfer, full):
    t = transfer
    if full:
        _full(t)
    _wait(t)
    t.target["error"] = 2
    t.plugin.check_recheck()
    t.tr.stop_torrents.assert_called_once_with(ids=[t.tid])
    t.qb.start_torrents.assert_called_once_with(ids=[t.tid])
    assert handoff.PAUSED not in t.source["tags"]
    assert handoff.REVIEW in t.target["labels"]
    t.plugin.transfer()
    t.tr.start_torrents.assert_called_once()
    t.qb.delete_torrents.assert_not_called()


def test_timeout_does_not_restart_until_target_stop_confirmed(transfer, monkeypatch):
    t = transfer
    _wait(t)
    monkeypatch.setattr(handoff, "time", lambda: 1700000600)
    t.tr.stop_torrents.side_effect = None
    t.plugin.check_recheck()
    t.tr.stop_torrents.assert_called_once_with(ids=[t.tid])
    t.qb.start_torrents.assert_not_called()
    t.target["status"] = 0
    t.plugin.check_recheck()
    t.qb.start_torrents.assert_called_once_with(ids=[t.tid])
    t.qb.delete_torrents.assert_not_called()


def test_manual_pause_or_changed_source_during_restart_never_taken_over(transfer):
    t = transfer
    t.target["status"] = 2
    t.plugin.transfer()
    t.source["state"] = "pausedUP"
    t.target["status"] = 0
    _restart(t)
    t.plugin.check_recheck()
    t.qb.start_torrents.assert_not_called()
    t.qb.stop_torrents.assert_not_called()
    t.tr.start_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()


@pytest.mark.parametrize("change", ["missing_marker", "replacement", "target_marker", "missing_source"])
def test_restart_requires_both_ownership_and_identity(transfer, change):
    t = transfer
    _wait(t)
    if change == "missing_marker":
        t.source["tags"] = t.source["tags"].replace(handoff.PAUSED, "")
    elif change == "replacement":
        t.source["added_on"] += 1
    elif change == "target_marker":
        t.target["labels"] = [handoff.ANNOUNCE]
    else:
        t.qb.get_completed_torrents.return_value.clear()
    t.target["trackerStats"][0].update(lastAnnounceTime=1700000002, lastAnnounceSucceeded=True)
    _restart(t)
    t.plugin.check_recheck()
    t.qb.start_torrents.assert_not_called()
    t.tr.stop_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()


def test_offline_during_verification_does_not_drop_pending(transfer):
    t = transfer
    t.target["status"] = 2
    t.plugin.transfer()
    query = t.tr.trc.get_torrents.side_effect
    t.tr.trc.get_torrents.side_effect = TimeoutError("secret-url-should-not-appear")
    t.plugin.check_recheck()
    assert t.tid in t.plugin._pending
    assert "secret-url" not in str(t.plugin.get_page())
    t.tr.trc.get_torrents.side_effect = query
    t.target["status"] = 0
    t.plugin.check_recheck()
    t.qb.delete_torrents.assert_called_once_with(ids=[t.tid], delete_file=False)


@pytest.mark.parametrize("change", [
    {"tags": "已整理, H&R, 免考"}, {"tags": "已整理, H&R待核验, 免考"},
    {"tags": "PT"}, {"tags": "已整理, 免考, 勿转移"}, {"tags": "已整理, 免考, 勿删"},
    {"tags": "已整理, 免考, 保留"}, {"tags": "免考"}, {"tags": "已整理"},
    {"state": "pausedUP"}, {"state": "stoppedUP"}, {"state": "checkingUP"},
    {"save_path": "/data2/TV"}, {"save_path": "/data/../data/TV"}, {"amount_left": 1},
])
def test_ineligible_sources_are_read_only(transfer, change):
    t = transfer
    t.source.update(change)
    t.plugin.transfer()
    t.tr.trc.add_torrent.assert_not_called()
    t.tr.add_torrent.assert_not_called()
    t.qb.stop_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()
    assert t.plugin._results[t.tid]["reason"]


@pytest.mark.parametrize("change", ["missing", "length", "replaced", "symlink"])
def test_local_file_identity_and_length_rechecked(transfer, tmp_path, change):
    t = transfer
    path = tmp_path / "TV" / "剧集" / "01.mkv"
    t.target["status"] = 2
    t.plugin.transfer()
    if change == "missing":
        path.rename(path.with_suffix(".!qB"))
    elif change == "length":
        path.write_bytes(b"short")
    elif change == "replaced":
        path.rename(path.with_suffix(".old"))
        path.write_bytes(b"z" * 100)
    else:
        path.unlink()
        path.symlink_to(tmp_path / "TV" / "剧集" / "02.mkv")
    t.target["status"] = 0
    t.plugin.check_recheck()
    t.tr.start_torrents.assert_not_called()
    t.qb.stop_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()


def test_source_stop_must_be_observed(transfer):
    t = transfer
    t.qb.stop_torrents.side_effect = None
    t.qb.stop_torrents.return_value = True
    t.plugin.transfer()
    t.tr.start_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()


def test_preview_and_manual_check_do_not_change_downloaders(transfer):
    t = transfer
    t.plugin.preview()
    assert "拟暂停添加" in str(t.plugin.get_page())
    t.plugin._preview_only = True
    t.plugin.transfer()
    t.plugin.check_recheck()
    t.tr.trc.add_torrent.assert_not_called()
    t.tr.add_torrent.assert_not_called()
    t.qb.stop_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()
    t.tr.trc.change_torrent.assert_not_called()
    t.plugin.save_data.assert_not_called()


@pytest.mark.parametrize("problem", ["not_installed", "timeout", "denied", "expired", "inheritance", "success"])
def test_hr_rechecked_before_pausing_and_transferred_only_on_confirmed_identity(transfer, monkeypatch, problem):
    t = transfer
    t.plugin._require_hr = True
    t.source["tags"] = "已整理, PT"
    def hr(action, *args):
        if action == "assessment":
            assert args == ("qb", t.tid, t.source["added_on"])
            if problem == "not_installed":
                return None
            if problem == "timeout":
                raise TimeoutError()
            return {"can_transfer": problem != "denied" and not (
                problem == "expired" and t.tr.trc.add_torrent.called)}
        assert action == "inherit_assessment"
        assert args == ("qb", "tr", t.tid, t.source["added_on"], t.target["addedDate"])
        assert t.source in t.qb.get_completed_torrents.return_value
        assert t.target["status"] == 6
        return problem == "success"

    monkeypatch.setattr(handoff, "_hr", hr)
    t.plugin.transfer()
    if problem in {"not_installed", "timeout", "denied"}:
        t.tr.trc.add_torrent.assert_not_called()
    if problem not in {"success", "inheritance"}:
        t.qb.stop_torrents.assert_not_called()
    if problem == "success":
        t.qb.delete_torrents.assert_called_once_with(ids=[t.tid], delete_file=False)
    else:
        t.qb.delete_torrents.assert_not_called()


@pytest.mark.parametrize("case", ["ok", "legacy", "changed_filter", "target_removed", "retry", "timeout", "stop"])
def test_only_confirmed_copies_go_to_hr_after_reload(transfer, monkeypatch, case):
    t = transfer
    t.plugin._require_hr = t.plugin._remainoldtag = True
    t.source["tags"] = "已整理, PT, H&R, H&R待核验, 分类/国产剧, 自定义"
    t.plugin._preserve_tag_names = "H&R，H&R待核验, 分类/国产剧, 自定义"
    t.plugin._torrent_tags.append("自定义")
    attempts = []

    def hr(method, *args, copied_labels=()):
        if method == "assessment":
            if case == "stop" and t.target["status"] == 6 and not stopped:
                stopped.append(True)
                t.plugin._event.set()
            return {"can_transfer": True}
        assert method == "inherit_assessment"
        assert args == ("qb", "tr", t.tid, t.source["added_on"], t.target["addedDate"])
        assert t.source in t.qb.get_completed_torrents.return_value
        assert t.target["status"] == 6
        attempts.append(list(copied_labels))
        if case == "timeout" and len(attempts) == 1:
            raise TimeoutError()
        return case != "retry" or len(attempts) > 1

    stopped = []
    monkeypatch.setattr(handoff, "_hr", hr)
    t.target["status"] = 2
    t.plugin.transfer()
    assert not attempts
    assert {"H&R", "H&R待核验", "分类/国产剧", "自定义"} <= set(t.target["labels"])
    if case == "legacy":
        t.target["labels"] = [s.rsplit("/", 1)[0] if s.startswith(handoff.MARK) else s
                              for s in t.target["labels"]]
    _restart(t)
    t.target["status"] = 0
    t.target["trackerStats"][0].update(lastAnnounceTime=1700000000, lastAnnounceSucceeded=True)
    t.plugin.check_recheck()
    assert not attempts and handoff.ANNOUNCE in t.target["labels"]
    t.target["labels"].append("PT")  # 用户在归档端手动添加同名标签
    expected = ["H&R", "H&R待核验"]
    if case == "legacy":
        expected = []
    elif case == "changed_filter":
        t.plugin._preserve_tag_names = ""
        expected = []
    elif case == "target_removed":
        t.target["labels"].remove("H&R待核验")
        expected = ["H&R"]
    _restart(t)
    t.target["trackerStats"][0]["lastAnnounceTime"] += 1
    t.plugin.check_recheck()
    if case == "stop":
        assert stopped and not attempts
        t.qb.delete_torrents.assert_not_called()
        _restart(t)
        t.plugin.check_recheck()
    assert attempts == [expected]
    if case in ("retry", "timeout"):
        t.qb.delete_torrents.assert_not_called()
        t.plugin.save_data.assert_not_called()
        _restart(t)
        t.plugin.check_recheck()
        assert attempts == [expected, expected]
    t.qb.delete_torrents.assert_called_once_with(ids=[t.tid], delete_file=False)
    t.qb.stop_torrents.assert_called_once()
    t.tr.start_torrents.assert_called_once()
    assert "PT" in t.target["labels"]
    assert not any(s.startswith(handoff.MARK) for s in t.target["labels"])


def test_manual_or_configured_labels_never_grant_ownership(transfer, monkeypatch):
    t = transfer
    t.plugin._require_hr = True
    t.plugin._remainoldtag = False
    t.source["tags"] = "已整理, H&R"
    t.plugin._torrent_tags.append("H&R")
    claims = []

    def hr(method, *args, copied_labels=()):
        if method == "assessment":
            return {"can_transfer": True}
        assert method == "inherit_assessment"
        claims.append(list(copied_labels))
        return False

    monkeypatch.setattr(handoff, "_hr", hr)
    t.plugin.transfer()
    assert claims == [[]]
    assert "H&R" in t.target["labels"]
    t.qb.delete_torrents.assert_not_called()
    t.plugin.save_data.assert_not_called()


def test_preexisting_paused_target_is_never_started(transfer):
    t = transfer
    t.tr.get_torrents.side_effect = lambda ids: ([Torrent(fields=t.target)], False)
    t.plugin.transfer()
    t.tr.start_torrents.assert_not_called()
    t.tr.trc.change_torrent.assert_not_called()
    t.qb.stop_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()


def test_deletion_must_be_confirmed(transfer):
    t = transfer
    t.qb.delete_torrents.side_effect = None
    t.qb.delete_torrents.return_value = True
    t.plugin._event.wait = Mock(return_value=False)
    t.plugin.transfer()
    t.plugin.check_recheck()
    t.plugin.transfer()
    t.qb.delete_torrents.assert_called_once_with(ids=[t.tid], delete_file=False)
    t.tr.start_torrents.assert_called_once_with(ids=[t.tid])
    t.qb.start_torrents.assert_not_called()
    t.plugin.save_data.assert_not_called()
    assert handoff.ANNOUNCE in t.target["labels"]
    assert "移除未确认" in str(t.plugin.get_page())


def test_scope_prevents_existing_or_new_handover(transfer):
    t = transfer
    t.plugin._scope = {"a" * 40}
    t.plugin.transfer()
    assert t.plugin._results == {}
    t.tr.trc.add_torrent.assert_not_called()
    t.qb.stop_torrents.assert_not_called()


def test_explicit_tracker_rejection_without_torrent_error_rolls_back(transfer):
    t = transfer
    _wait(t)
    t.target["trackerStats"][0].update(lastAnnounceTime=1700000002, lastAnnounceSucceeded=False)
    t.plugin.check_recheck()
    t.tr.stop_torrents.assert_called_once()
    t.qb.start_torrents.assert_called_once()
    t.qb.delete_torrents.assert_not_called()


@pytest.mark.parametrize("message", ["Unregistered torrent", "Invalid passkey", "Tracker did not respond"])
def test_tr_success_flag_cannot_override_rejection_text(transfer, message):
    t = transfer
    _wait(t)
    t.target["trackerStats"][0].update(lastAnnounceTime=1700000002, lastAnnounceSucceeded=True,
                                       lastAnnounceResult=message)
    t.plugin.check_recheck()
    t.plugin.transfer()
    t.tr.stop_torrents.assert_called_once()
    t.qb.start_torrents.assert_called_once()
    t.qb.delete_torrents.assert_not_called()
    assert handoff.REVIEW in t.target["labels"]


def test_multiple_tracker_tiers_must_report_but_can_finish_at_different_times(transfer, tmp_path):
    t = transfer
    second = "https://second.invalid/announce"
    path = tmp_path / f"{t.tid}.torrent"
    metadata = bdecode(path.read_bytes())
    metadata["announce-list"] = [[metadata["announce"]], [second]]
    path.write_bytes(bencode(metadata))
    t.qb.qbc.torrents_trackers.return_value.append({"tier": 1, "url": second})
    t.target["trackerStats"].append({"tier": 1, "announce": second})
    t.plugin.transfer()
    t.qb.delete_torrents.assert_not_called()
    t.target["trackerStats"][1].update(lastAnnounceTime=1700000005, lastAnnounceSucceeded=True)
    t.plugin.check_recheck()
    t.qb.delete_torrents.assert_called_once_with(ids=[t.tid], delete_file=False)


def test_new_configuration_is_preview_by_default(transfer):
    t = transfer
    t.plugin.init_plugin(dict(fromdownloader="qb", todownloader="tr", frompath="/data",
                              topath="/media", fromtorrentpath=t.plugin._fromtorrentpath,
                              local_root=t.plugin._local_root, deletesource=True, autostart=True))
    t.plugin.transfer()
    assert "拟暂停添加" in str(t.plugin.get_page())
    t.tr.trc.add_torrent.assert_not_called()
    t.qb.stop_torrents.assert_not_called()


def test_cutover_excludes_existing_torrents(transfer):
    transfer.plugin._added_after = 200
    transfer.source.update(added_on=200)
    transfer.plugin.transfer()
    transfer.tr.trc.add_torrent.assert_not_called()
    transfer.tr.add_torrent.assert_not_called()
    transfer.qb.stop_torrents.assert_not_called()


def _other_pending(t, phase=handoff.ANNOUNCE, status=6):
    tid = "b" * 40
    stamp = 1699999990 if phase == handoff.ANNOUNCE else 0
    labels = [phase, f"{handoff.MARK}earlier/{stamp}/0", "保留"]
    target = Torrent(fields={"id": 99, "hashString": tid, "labels": labels,
                             "status": status, "addedDate": 1699999980})
    t.tr.trc.get_torrents.side_effect = lambda ids, arguments: [target]
    t.plugin._batch_size = 1
    t.target["status"] = 2  # 新增任务仅在校验，不会发起交接。
    return tid


@pytest.mark.parametrize(("phase", "status"), [
    (handoff.ANNOUNCE, 6), (handoff.ANNOUNCE, 0), (handoff.VERIFY, 1), (handoff.VERIFY, 2),
])
def test_confirmed_orphan_frees_only_its_slot_and_keeps_labels(transfer, phase, status):
    t = transfer
    old = _other_pending(t, phase, status)
    t.plugin.transfer()
    t.tr.trc.add_torrent.assert_called_once()
    assert t.plugin._pending == {t.tid}
    assert "不占用" in t.plugin._results[old]["reason"]
    assert [entry.kwargs["ids"] for entry in t.qb.get_torrents.call_args_list[:2]] == [[old], None]
    t.tr.trc.change_torrent.assert_not_called()
    t.tr.start_torrents.assert_not_called()
    t.tr.stop_torrents.assert_not_called()
    t.qb.stop_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()


@pytest.mark.parametrize("state", ["checkingUP", "missingFiles", "stoppedDL", "downloading", "stoppedUP"])
def test_source_missing_from_completed_list_but_still_present_is_not_orphan(transfer, state):
    t = transfer
    old = _other_pending(t)
    hidden = dict(t.source, hash=old, state=state)
    t.qb.get_torrents.side_effect = lambda ids: (
        TorrentInfoList([r for r in [t.source, hidden] if ids is None or r["hash"] in ids]), False)
    t.plugin.transfer()
    assert t.plugin._pending == {old}
    assert "保留交接名额" in t.plugin._results[old]["reason"]
    assert "本批上限" in t.plugin._results[t.tid]["reason"]
    t.tr.trc.add_torrent.assert_not_called()
    t.tr.trc.change_torrent.assert_not_called()
    t.tr.start_torrents.assert_not_called()
    t.qb.start_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()


@pytest.mark.parametrize("fault", [
    "offline", "targeted_error", "all_error", "missing_list", "non_list", "truncated",
    "duplicate", "missing_hash", "invalid_hash", "missing_added", "missing_state", "changed",
    "only_targeted", "only_all", "targeted_other",
])
def test_inconclusive_lookup_never_frees_a_slot(transfer, fault):
    t = transfer
    old = _other_pending(t)
    hidden = dict(t.source, hash=old)
    targeted, all_rows = [], [t.source]
    if fault == "offline":
        t.qb.get_completed_torrents.return_value = None
    elif fault == "missing_list":
        all_rows = None
    elif fault == "non_list":
        all_rows = {}
    elif fault == "truncated":
        all_rows = []
    elif fault == "duplicate":
        all_rows.append(t.source)
    elif fault in {"missing_hash", "invalid_hash", "missing_added", "missing_state"}:
        key = {"missing_added": "added_on", "missing_state": "state"}.get(fault, "hash")
        all_rows.append(dict(hidden, **{key: "bad" if fault == "invalid_hash" else None}))
    elif fault == "changed":
        all_rows = [dict(t.source, added_on=t.source["added_on"] + 1)]
    elif fault == "only_targeted":
        targeted.append(hidden)
    elif fault == "only_all":
        all_rows.append(hidden)
    elif fault == "targeted_other":
        targeted.append(t.source)
    t.qb.get_torrents.side_effect = lambda ids: (
        (all_rows, fault == "all_error") if ids is None else (targeted, fault == "targeted_error"))
    t.plugin._pending = {old}
    t.plugin._results = {}
    t.plugin.transfer()
    assert t.plugin._pending == {old}
    assert "暂缓" in t.plugin._results[""]["reason"]
    t.tr.trc.add_torrent.assert_not_called()
    t.tr.trc.change_torrent.assert_not_called()
    t.tr.start_torrents.assert_not_called()
    t.tr.stop_torrents.assert_not_called()
    t.qb.start_torrents.assert_not_called()
    t.qb.stop_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()


def test_short_delete_visibility_delay_does_not_repeat_delete(transfer):
    t = transfer
    original = t.qb.delete_torrents.side_effect
    t.plugin._event.wait = Mock(return_value=False)

    def delayed(**kwargs):
        original(**kwargs)
        t.qb.get_torrents.side_effect = [
            (TorrentInfoList([t.source]), False), (TorrentInfoList([]), False), (TorrentInfoList([]), False)]
        return True

    t.qb.delete_torrents.side_effect = delayed
    t.plugin.transfer()
    t.qb.delete_torrents.assert_called_once_with(ids=[t.tid], delete_file=False)
    t.plugin._event.wait.assert_called_once_with(0.2)
    t.plugin.save_data.assert_called_once()
    assert t.target["labels"] == ["分类/国产剧", "转移做种"]
    assert not t.plugin._pending


@pytest.mark.parametrize("fault", ["rpc_timeout", "read_failed", "label_failed"])
def test_lost_confirmation_after_actual_removal_is_warning_only_even_after_restart(transfer, fault):
    t = transfer
    original = t.qb.delete_torrents.side_effect
    query = t.qb.get_torrents.side_effect

    def uncertain(**kwargs):
        original(**kwargs)
        if fault == "rpc_timeout":
            raise TimeoutError()
        if fault == "read_failed":
            t.qb.get_torrents.side_effect = lambda ids: ([], True)
        if fault == "label_failed":
            t.tr.trc.change_torrent.side_effect = TimeoutError()
        return True

    t.qb.delete_torrents.side_effect = uncertain
    t.plugin.transfer()
    t.plugin.save_data.assert_not_called()
    labels = list(t.target["labels"])
    assert handoff.ANNOUNCE in labels
    t.qb.get_torrents.side_effect = query
    t.tr.trc.change_torrent.reset_mock()
    _restart(t)
    t.plugin.check_recheck()
    assert "不占用" in t.plugin._results[t.tid]["reason"]
    assert not t.plugin._pending
    t.qb.get_torrents.reset_mock()
    t.plugin.check_recheck()
    t.qb.get_torrents.assert_not_called()
    t.plugin.transfer()
    assert labels == t.target["labels"]
    t.tr.trc.change_torrent.assert_not_called()
    t.qb.delete_torrents.assert_called_once_with(ids=[t.tid], delete_file=False)
    t.tr.start_torrents.assert_called_once_with(ids=[t.tid])
    t.qb.start_torrents.assert_not_called()
    t.tr.stop_torrents.assert_not_called()
    t.plugin.save_data.assert_not_called()


@pytest.mark.parametrize("fault", ["still_present", "bad_reply", "malformed", "replaced", "rejected", "timeout"])
def test_ambiguous_removal_never_retries_or_changes_target(transfer, fault):
    t = transfer
    t.plugin._event.wait = Mock(return_value=False)
    query = t.qb.get_torrents.side_effect

    def uncertain(**kwargs):
        if fault == "timeout":
            raise TimeoutError()
        if fault == "rejected":
            return False
        result = {
            "still_present": ([t.source], False),
            "bad_reply": ([], None),
            "malformed": ([{}], False),
            "replaced": ([dict(t.source, added_on=t.source["added_on"] + 10)], False),
        }[fault]
        t.qb.get_torrents.side_effect = lambda ids: ([], False) if ids else result
        return True

    t.qb.delete_torrents.side_effect = uncertain
    t.plugin.transfer()
    assert handoff.ANNOUNCE in t.target["labels"]
    t.qb.get_torrents.side_effect = query
    t.tr.trc.change_torrent.reset_mock()
    t.plugin.check_recheck()
    t.plugin.transfer()
    t.qb.delete_torrents.assert_called_once_with(ids=[t.tid], delete_file=False)
    t.tr.start_torrents.assert_called_once_with(ids=[t.tid])
    t.tr.trc.change_torrent.assert_not_called()
    t.qb.start_torrents.assert_not_called()
    t.tr.stop_torrents.assert_not_called()
    t.plugin.save_data.assert_not_called()


def test_resume_temporary_source_loss_stays_pending_until_consistent(transfer):
    t = transfer
    _wait(t)
    read = t.qb.get_torrents.side_effect
    t.qb.get_torrents.side_effect = lambda ids: ([], False) if ids else read(ids)
    t.tr.trc.change_torrent.reset_mock()
    t.plugin.check_recheck()
    assert "不一致" in t.plugin._results[""]["reason"]
    assert t.plugin._pending == {t.tid}
    t.qb.get_torrents.side_effect = read
    t.plugin.check_recheck()
    assert "等待本次做种上报成功" in t.plugin._results[t.tid]["reason"]
    t.qb.delete_torrents.assert_not_called()
    t.qb.start_torrents.assert_not_called()
    t.tr.trc.change_torrent.assert_not_called()
    t.tr.start_torrents.assert_called_once_with(ids=[t.tid])


@pytest.fixture
def historical(transfer, monkeypatch):
    """两个客户端原本都在运行，站点只接受源端上报。"""
    t = transfer
    t.plugin._added_after = 1650000000
    t.plugin._historical_hashes = {t.tid}
    t.plugin._deleteduplicate = False
    t.plugin._require_hr = True
    t.source["tags"] = "PT"
    t.source["downloaded"] = 0
    t.exit = Mock(return_value=None)
    t.target.update(status=6, error=1, labels=["转移做种", "已整理"])
    t.stat = t.target["trackerStats"][0]
    t.stat.update(lastAnnounceTime=1699999980, lastAnnounceSucceeded=False, lastAnnounceTimedOut=False,
                  nextAnnounceTime=1700000280, lastAnnounceStartTime=1699999970,
                  lastAnnounceResult="You cannot seed the same torrent from more than 1 client.")
    t.tr.get_torrents.side_effect = lambda ids: ([Torrent(fields=t.target)], False)
    t.now = 1700000000
    t.hr = {"qb": True, "tr": True}
    t.site = 3

    def hr(method, *args):
        if method == "protection_tags":
            return ["保护标签"]
        if method == "confirmed_protection_tag":
            return getattr(t, "confirmed_tag", "H&R")
        if method == "tracker_site":
            return t.site
        if method == "duplicate_exit":
            return t.exit(*args)
        assert method == "assessment"
        name, tid, added, sites = args
        assert tid == t.tid and sites == [t.site]
        assert added == (t.source["added_on"] if name == "qb" else t.target["addedDate"])
        return dict(state="released", fresh=True, can_transfer=t.hr[name], valid_until=1700090000)

    def restore(ids):
        assert ids == [t.tid]
        t.source.update(state="stalledUP")
        return True

    t.qb.start_torrents.side_effect = restore
    monkeypatch.setattr(handoff, "time", lambda: t.now)
    monkeypatch.setattr(handoff, "_hr", hr)
    return t


def _history_success(t):
    t.now += 300
    t.target["error"] = 0
    t.stat.update(lastAnnounceSucceeded=True, lastAnnounceTime=t.now - 1, lastAnnounceStartTime=t.now - 2,
                  lastAnnounceResult="Success")


def _history_restart(t):
    old = t.plugin
    _restart(t)
    t.plugin._historical_hashes = old._historical_hashes
    t.plugin._added_after = old._added_after


def _assert_archive_untouched(t):
    t.tr.trc.add_torrent.assert_not_called()
    t.tr.trc.change_torrent.assert_not_called()
    t.tr.trc.reannounce_torrent.assert_not_called()
    t.tr.start_torrents.assert_not_called()
    t.tr.stop_torrents.assert_not_called()


@pytest.mark.parametrize("reload", [False, True])
def test_historical_trial_removes_only_idle_source_after_fresh_ack(historical, reload):
    t = historical
    t.plugin.transfer()
    assert t.source["state"] == "stoppedUP"
    assert t.tid in t.plugin._history_pending
    if reload:
        _history_restart(t)
    t.plugin.check_recheck()
    t.qb.delete_torrents.assert_not_called()
    _history_success(t)
    t.plugin.check_recheck()
    t.plugin.check_recheck()
    assert not t.plugin._history_pending
    t.qb.stop_torrents.assert_called_once_with(ids=[t.tid])
    t.qb.delete_torrents.assert_called_once_with(ids=[t.tid], delete_file=False)
    t.qb.start_torrents.assert_not_called()
    t.exit.assert_not_called()
    _assert_archive_untouched(t)


@pytest.mark.parametrize("conflict", [True, False])
@pytest.mark.parametrize("reason", ["archive_tag", "custom_tag", "source_denied", "archive_denied"])
def test_historical_account_exit_only_removes_duplicate_source(historical, conflict, reason):
    t = historical
    if reason == "custom_tag":
        t.confirmed_tag = "保护标签"
        t.target["labels"].append(t.confirmed_tag)
    elif reason == "archive_tag":
        t.target["labels"].append("H&R")
    else:
        t.hr["qb" if reason == "source_denied" else "tr"] = False
    t.exit.return_value = dict(allowed=True, owned=[], valid_until=t.now + 900)
    if not conflict:
        _history_success(t)
    t.plugin.transfer()
    t.qb.delete_torrents.assert_not_called()
    if conflict:
        t.qb.stop_torrents.assert_called_once_with(ids=[t.tid])
        _history_restart(t)
    else:
        t.qb.stop_torrents.assert_not_called()
    _history_success(t)
    t.plugin.transfer()
    assert t.exit.call_count >= 3
    t.exit.assert_called_with("qb", "tr", t.tid, t.source["added_on"], t.target["addedDate"], t.site)
    t.qb.delete_torrents.assert_called_once_with(ids=[t.tid], delete_file=False)
    t.qb.start_torrents.assert_not_called()
    _assert_archive_untouched(t)


@pytest.mark.parametrize("result", [
    None, True, {}, {"allowed": 1}, {"allowed": False}, {"owned": ["H&R"]}, {"owned": None},
    {"owned": ()}, {"valid_until": 1700000000}, {"valid_until": "1700010000"},
    {"valid_until": float("nan")}, {"valid_until": float("inf")},
])
def test_unsafe_exit_permit_cannot_stop_source(historical, result):
    t = historical
    t.target["labels"].append("H&R")
    defaults = dict(allowed=True, owned=[], valid_until=t.now + 900)
    t.exit.return_value = defaults | result if isinstance(result, dict) and result else result
    t.plugin.transfer()
    t.exit.assert_called_once()
    t.qb.stop_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()
    _assert_archive_untouched(t)


@pytest.mark.parametrize("change", [
    "downloaded", "missing_amount", "bad_amount", "src_protected", "src_hr", "dst_protected",
    "dst_pending", "dst_trial", "not_history",
])
def test_account_exit_cannot_override_non_hr_guards(historical, change):
    t = historical
    t.target["labels"].append("H&R")
    t.exit.return_value = dict(allowed=True, owned=[], valid_until=t.now + 900)
    if change == "downloaded":
        t.source["downloaded"] = 1
    if change == "bad_amount":
        t.source["downloaded"] = False
    if change == "missing_amount":
        del t.source["downloaded"]
    if change.startswith("src_"):
        t.source["tags"] += ", H&R" if change == "src_hr" else ", 保护标签"
    if change.startswith("dst_"):
        t.target["labels"].append({"dst_protected": "保护标签", "dst_pending": "H&R待核验",
                                    "dst_trial": handoff.TRIAL + "old"}[change])
    if change == "not_history":
        t.plugin._historical_hashes = set()
        t.plugin._added_after = 0
        t.plugin._deleteduplicate = True
        t.source["tags"] += ", 已整理"
        _history_success(t)
    t.plugin.transfer()
    _history_success(t)
    t.plugin.transfer()
    t.exit.assert_not_called()
    t.qb.stop_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()
    _assert_archive_untouched(t)


@pytest.mark.parametrize("change", ["lost_permit", "helper_error", "downloaded", "reject"])
def test_account_exit_revalidated_immediately_before_delete(historical, change):
    t = historical
    t.target["labels"].append("H&R")
    ok = dict(allowed=True, owned=[], valid_until=t.now + 900)
    t.exit.return_value = ok
    t.plugin.transfer()
    t.qb.stop_torrents.assert_called_once()
    _history_success(t)
    if change == "lost_permit":
        t.exit.side_effect = [ok, dict(ok, allowed=False)]
    elif change == "helper_error":
        t.exit.side_effect = [ok, TimeoutError()]
    elif change == "downloaded":
        t.source["downloaded"] = 1
    elif change == "reject":
        t.stat["lastAnnounceResult"] = "You cannot seed the same torrent from more than 1 client."
    t.plugin.check_recheck()
    assert handoff.REVIEW in t.source["tags"] and handoff.TRIAL not in t.source["tags"]
    _history_restart(t)
    t.plugin.transfer()
    t.qb.start_torrents.assert_called_once()
    t.qb.stop_torrents.assert_called_once()
    t.qb.delete_torrents.assert_not_called()
    _assert_archive_untouched(t)


def test_historical_target_rechecked_after_writing_trial_label(historical):
    t = historical
    add = t.qb.qbc.torrents_add_tags.side_effect

    def protect(**kwargs):
        add(**kwargs)
        t.target["labels"].append("保留")

    t.qb.qbc.torrents_add_tags.side_effect = protect
    t.plugin.transfer()
    assert t.source["tags"] == "PT"
    t.qb.stop_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()
    _assert_archive_untouched(t)


@pytest.mark.parametrize("fault", [
    "preview", "no_whitelist", "no_cutoff", "recent", "other_scope", "no_target", "download",
    "manual_pause", "busy", "forced", "wait_unknown", "due_late", "timeout", "not_duplicate",
    "hr_disabled", "source_hr", "archive_hr", "protected_source", "protected_target", "no_delete",
    "incomplete", "different_root", "excluded_label", "wrong_tracker", "changed_selection",
])
def test_historical_whitelist_cannot_broaden_scope_or_skip_protections(historical, fault):
    t = historical
    if fault == "preview":
        t.plugin._preview_only = True
    if fault == "no_whitelist":
        t.plugin._historical_hashes = set()
        t.plugin._deleteduplicate = True
    if fault == "no_cutoff":
        t.plugin._added_after = 0
    if fault == "recent":
        t.source.update(added_on=1660000000)
    if fault == "other_scope":
        t.plugin._scope = {"e" * 40}
    if fault == "no_target":
        t.tr.get_torrents.side_effect = lambda ids: ([], False)
        t.source.update(tags="PT, 已整理")
    if fault == "download":
        t.source.update(state="downloading")
    if fault == "manual_pause":
        t.source.update(state="stoppedUP")
    if fault == "busy":
        t.source.update(num_leechs=1)
    if fault == "forced":
        t.source.update(force_start=True)
    if fault == "wait_unknown":
        t.stat["nextAnnounceTime"] = 0
    if fault == "due_late":
        t.stat["nextAnnounceTime"] = t.now + 86400
    if fault == "timeout":
        t.stat["lastAnnounceTimedOut"] = True
    if fault == "not_duplicate":
        t.stat["lastAnnounceResult"] = "Unregistered torrent"
    if fault == "hr_disabled":
        t.plugin._require_hr = False
    if fault == "source_hr":
        t.hr["qb"] = False
    if fault == "archive_hr":
        t.hr["tr"] = False
    if fault == "protected_source":
        t.source.update(tags="PT, 保留")
    if fault == "protected_target":
        t.target["labels"].append("H&R")
    if fault == "no_delete":
        t.plugin._deletesource = False
    if fault == "incomplete":
        t.target["leftUntilDone"] = 1
    if fault == "different_root":
        t.target["downloadDir"] = "/media/old"
    if fault == "excluded_label":
        t.plugin._nolabels = "PT"
    if fault == "wrong_tracker":
        t.stat["announce"] += "other"
    if fault == "changed_selection":
        t.target["fileStats"][1]["wanted"] = True
    t.plugin.transfer()
    t.plugin.check_recheck()
    t.qb.stop_torrents.assert_not_called()
    t.qb.start_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()
    t.qb.qbc.torrents_add_tags.assert_not_called()
    _assert_archive_untouched(t)


@pytest.mark.parametrize("fault", [
    "duplicate", "timeout", "deadline", "hr_changed", "site_changed", "target_changed",
    "archive_offline", "old_announce", "stale_message", "too_late", "bad_path",
])
def test_failed_historical_trial_restores_once_without_stopping_archive(historical, fault):
    t = historical
    t.plugin.transfer()
    if fault == "deadline":
        t.now += 601
    elif fault == "duplicate":
        t.stat["lastAnnounceTime"] = t.now + 300
    else:
        _history_success(t)
    if fault == "timeout":
        t.stat["lastAnnounceTimedOut"] = True
    if fault == "hr_changed":
        t.hr["tr"] = False
    if fault == "site_changed":
        t.site = 9
    if fault == "target_changed":
        t.target["addedDate"] += 1
    if fault == "archive_offline":
        t.tr.trc.get_torrent.side_effect = TimeoutError()
    if fault == "old_announce":
        t.stat["lastAnnounceStartTime"] = 1699999990
    if fault == "stale_message":
        t.stat["lastAnnounceResult"] = "Reject"
    if fault == "too_late":
        t.stat["lastAnnounceTime"] = 1700000601
    if fault == "bad_path":
        t.target.update(downloadDir="/media/other")
    _history_restart(t)
    t.plugin.check_recheck()
    assert handoff.REVIEW in t.source["tags"]
    assert handoff.TRIAL not in t.source["tags"]
    assert not t.plugin._history_pending
    t.plugin.transfer()
    t.qb.stop_torrents.assert_called_once_with(ids=[t.tid])
    t.qb.start_torrents.assert_called_once_with(ids=[t.tid])
    t.qb.delete_torrents.assert_not_called()
    _assert_archive_untouched(t)


@pytest.mark.parametrize("fault", ["unlisted", "marker_lost", "changed_id", "scope_changed"])
def test_historical_manual_takeover_never_auto_resumes(historical, fault):
    t = historical
    t.plugin.transfer()
    _history_restart(t)
    t.now += 700
    if fault == "unlisted":
        t.plugin._historical_hashes = set()
    if fault == "marker_lost":
        t.source.update(tags="PT")
    if fault == "changed_id":
        t.source["added_on"] += 1
    if fault == "scope_changed":
        t.plugin._scope = {"e" * 40}
    t.plugin.check_recheck()
    t.plugin.transfer()
    t.qb.start_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()
    _assert_archive_untouched(t)


def test_historical_healthy_archive_uses_passive_confirmation(historical):
    t = historical
    _history_success(t)
    t.plugin.transfer()
    t.qb.delete_torrents.assert_not_called()
    _history_success(t)
    t.plugin.transfer()
    t.qb.delete_torrents.assert_called_once_with(ids=[t.tid], delete_file=False)
    t.qb.stop_torrents.assert_not_called()
    _assert_archive_untouched(t)


def test_historical_label_write_cannot_claim_concurrent_user_pause(historical):
    t = historical
    add_tag = t.qb.qbc.torrents_add_tags.side_effect

    def user_pause(**kwargs):
        add_tag(**kwargs)
        t.source["state"] = "stoppedUP"

    t.qb.qbc.torrents_add_tags.side_effect = user_pause
    t.plugin.transfer()
    _history_restart(t)
    t.plugin.check_recheck()
    assert t.source["tags"] == "PT"
    t.qb.stop_torrents.assert_not_called()
    t.qb.start_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()


def test_historical_configuration_resets_without_touching_normal_permission(historical):
    t = historical
    t.plugin.init_plugin({"enabled": False, "historical_hashes": f"{t.tid.upper()}，\n{'a'*40}"})
    assert t.plugin._historical_hashes == {t.tid, 'a' * 40}
    assert not t.plugin._deleteduplicate
    t.plugin.init_plugin({"enabled": False})
    assert not t.plugin._historical_hashes


def test_historical_lost_deletion_never_resumes_or_repeats(historical):
    t = historical
    t.plugin.transfer()
    _history_success(t)
    t.qb.delete_torrents.side_effect = TimeoutError()
    t.plugin.check_recheck()
    t.plugin.check_recheck()
    t.plugin.transfer()
    t.qb.delete_torrents.assert_called_once_with(ids=[t.tid], delete_file=False)
    t.qb.start_torrents.assert_not_called()
    _assert_archive_untouched(t)


def test_tr405_reports_conflict_as_success_then_rejects_again(historical):
    t = historical
    t.stat["lastAnnounceSucceeded"] = True
    t.plugin.transfer()
    assert t.source["state"] == "stoppedUP"
    t.now += 300
    t.target["error"] = 0
    t.stat.update(lastAnnounceTime=t.now, lastAnnounceStartTime=t.now - 1)
    t.plugin.check_recheck()
    t.qb.start_torrents.assert_called_once_with(ids=[t.tid])
    t.qb.delete_torrents.assert_not_called()
    _assert_archive_untouched(t)


@pytest.mark.parametrize("tier", [0, 1])
def test_tr405_one_duplicate_overrides_successful_peer_tracker(transfer, tier):
    t = transfer
    second = "https://another.invalid/announce"
    t.qb.qbc.torrents_trackers.return_value.append({"tier": tier, "url": second})
    t.target["trackerStats"].append({"tier": tier, "announce": second, "lastAnnounceTime": 0})
    _observe_duplicate(t)
    t.target["trackerStats"][1].update(
        lastAnnounceSucceeded=True, lastAnnounceTime=1700000001, lastAnnounceTimedOut=False,
        lastAnnounceResult="You cannot seed the same torrent from more than 1 client.")
    t.plugin.transfer()
    t.qb.delete_torrents.assert_not_called()
    _assert_archive_untouched(t)


def _trimmed_new_target(t, tmp_path, incomplete=True):
    original = t.files[0]["name"]
    parts = original.split("/")
    trim = "/".join(p.strip(" ") for p in parts)
    i, = [i for i, p in enumerate(parts) if p.strip(" ") != p]
    location = "/".join(trim.split("/")[:i + 1])
    t.target["files"][0].update(name=trim, bytesCompleted=0)
    t.target.update(percentDone=0, leftUntilDone=100, haveValid=0)
    directory = tmp_path / "incomplete"
    directory.mkdir()
    t.plugin._incomplete_mapping = f"/downloads/incomplete={directory}"
    t.tr.trc.get_session.return_value = SimpleNamespace(
        incomplete_dir_enabled=incomplete, incomplete_dir="/downloads/incomplete")

    def rename(method, arguments, ids, require_ids):
        assert method == "torrent-rename-path" and ids == [t.tid] and require_ids is True
        assert arguments == {"name": parts[i], "path": location}
        assert t.target["status"] == 0 and t.source["state"] == "stalledUP"
        t.target["files"][0]["name"] = original
        return dict(arguments, id=12)

    t.tr.trc._request.side_effect = rename
    t.tr.trc.verify_torrent.side_effect = lambda ids: t.target.update(status=2)
    return directory


@pytest.mark.parametrize("transfer", [("电影 ", ["正片.mkv"]), (" 电影", ["正片.mkv"]),
                                       ("电影", [" 正片.mkv"])], indirect=True)
@pytest.mark.parametrize("incomplete", [True, False])
def test_repair_only_own_empty_target_then_verify(transfer, tmp_path, incomplete):
    t = transfer
    _trimmed_new_target(t, tmp_path, incomplete)
    path = tmp_path / "TV" / t.files[0]["name"]
    initial = path.stat()
    t.target.update(status=2)
    t.plugin.transfer()
    t.tr.add_torrent.assert_called_once()
    t.tr.trc._request.assert_not_called()
    t.target.update(status=0)
    t.plugin.check_recheck()
    assert t.tr.trc._request.call_count == 1, t.plugin._results
    t.tr.trc.verify_torrent.assert_called_once_with(ids=[t.tid])
    t.plugin.check_recheck()
    t.qb.stop_torrents.assert_not_called()
    t.tr.start_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()
    t.target.update(status=0, percentDone=1, leftUntilDone=0, haveValid=100)
    t.target["files"][0]["bytesCompleted"] = 100
    t.plugin.check_recheck()
    t.tr.start_torrents.assert_called_once_with(ids=[t.tid])
    t.qb.delete_torrents.assert_called_once_with(ids=[t.tid], delete_file=False)
    assert handoff.literal.LABEL not in t.target["labels"]
    assert path.stat().st_ino == initial.st_ino and path.stat().st_mtime_ns == initial.st_mtime_ns


@pytest.mark.parametrize("transfer", [("电影 ", ["正片.mkv"])], indirect=True)
@pytest.mark.parametrize("case", [
    "existing", "restart", "nonempty", "manual", "active", "downloaded", "wrong_labels", "replaced",
    "bad_mapping", "new_mapping", "disk_file", "disk_dir", "disk_link", "disk_part", "temp_dir", "temp_part",
    "temp_raw", "temp_link", "preview", "changed_inode", "paused_qb", "unexpected_path", "missing_marker",
])
def test_literal_repair_failure_never_moves_or_starts(transfer, tmp_path, case):
    t = transfer
    directory = _trimmed_new_target(t, tmp_path)
    path = tmp_path / "TV" / t.files[0]["name"]
    if case == "existing":
        t.tr.get_torrents.side_effect = lambda ids: ([Torrent(fields=t.target)], False)
    if case == "preview":
        t.plugin.preview()
        t.tr.add_torrent.assert_not_called()
    else:
        t.target["status"] = 2
        t.plugin.transfer()
        t.target["status"] = 0
        if case == "restart":
            _restart(t)
        elif case == "manual":
            t.target["startDate"] = 1699999999
        elif case == "active":
            t.target["status"] = 6
        elif case == "downloaded":
            t.target["downloadedEver"] = 1
        elif case == "nonempty":
            t.target["files"][0]["bytesCompleted"] = 1
        elif case == "wrong_labels":
            t.target["labels"].append("人工保留")
        elif case == "missing_marker":
            t.target["labels"].remove(handoff.literal.LABEL)
        elif case == "replaced":
            t.target["addedDate"] += 1
        elif case == "bad_mapping":
            t.plugin._incomplete_mapping = ""
        elif case == "new_mapping":
            t.tr.trc.get_session.return_value.incomplete_dir = "/other"
        elif case in ("disk_dir", "temp_dir"):
            ((path.parent.parent if case == "disk_dir" else directory) / "电影").mkdir()
        elif case == "disk_file":
            (path.parent.parent / "电影").write_text("x")
        elif case == "temp_raw":
            (directory / "电影 ").mkdir()
        elif case in ("disk_part", "temp_part"):
            ((path.parent.parent if case == "disk_part" else directory) / "电影.part").write_text("x")
        elif case in ("disk_link", "temp_link"):
            ((path.parent.parent if case == "disk_link" else directory) / "电影").symlink_to(tmp_path / "missing")
        elif case == "changed_inode":
            path.rename(path.with_suffix(".old"))
            path.write_bytes(b"x" * 100)
        elif case == "paused_qb":
            t.source.update(state="stoppedUP")
        elif case == "unexpected_path":
            t.target["files"][0]["name"] = "其它/正片.mkv"
        t.plugin.transfer()
    t.tr.trc._request.assert_not_called()
    t.tr.trc.verify_torrent.assert_not_called()
    t.tr.start_torrents.assert_not_called()
    t.qb.stop_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()


@pytest.mark.parametrize("transfer", [("电影 ", ["正片.mkv"])], indirect=True)
@pytest.mark.parametrize("case", ["rpc_timeout", "unchanged", "recheck_timeout", "initial_zero", "missing",
                                  "bad_count", "wrong_name", "changed_inode", "link_after", "manual_start"])
def test_after_literal_rename_unchanged_on_uncertainty(transfer, tmp_path, case):
    t = transfer
    directory = _trimmed_new_target(t, tmp_path)
    if case == "rpc_timeout":
        t.tr.trc._request.side_effect = TimeoutError()
    if case == "unchanged":
        t.tr.trc._request.side_effect = None
        t.tr.trc._request.return_value = dict(name="电影 ", path="电影")
    if case == "recheck_timeout":
        t.tr.trc.verify_torrent.side_effect = TimeoutError()
    t.plugin.transfer()
    t.tr.trc._request.assert_called_once()
    t.target.update(status=0, percentDone=1, leftUntilDone=0, haveValid=100)
    t.target["files"][0]["bytesCompleted"] = 100
    if case == "initial_zero":
        t.target.update(percentDone=0, leftUntilDone=100, haveValid=0)
        t.target["files"][0]["bytesCompleted"] = 0
    elif case == "missing":
        t.target["files"][0]["bytesCompleted"] = 99
    elif case == "bad_count":
        t.target["haveValid"] = 99
    elif case == "wrong_name":
        t.target["files"][0]["name"] = "电影/正片.mkv"
    elif case == "changed_inode":
        path = tmp_path / "TV" / t.files[0]["name"]
        path.rename(path.with_suffix(".old"))
        path.write_bytes(b"x" * 100)
    elif case == "link_after":
        (directory / "电影").symlink_to(tmp_path / "missing")
    elif case == "manual_start":
        t.target["startDate"] = 1699999999
    t.plugin.transfer()
    t.tr.trc._request.assert_called_once()
    t.tr.start_torrents.assert_not_called()
    t.qb.stop_torrents.assert_not_called()
    t.qb.delete_torrents.assert_not_called()
