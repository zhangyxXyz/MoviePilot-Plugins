"""只用下载器替身确认选集不会被当成完整的辅种来源。"""
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from transmission_rpc import Torrent

from app.plugins import iyuuautoseed as plugin


def tr(key, **fields):
    row = dict(id=1, hashString=key, name="A Show", status=6, labels=[], addedDate=100,
               downloadDir="/media/TV", totalSize=300, sizeWhenDone=300, haveValid=300,
               haveUnchecked=0, leftUntilDone=0, error=0, percentDone=1)
    row.update(fields)
    return Torrent(fields=row)


@pytest.mark.parametrize("changes", [
    {"sizeWhenDone": 100, "haveValid": 100},  # 选集完成，整包未完成
    {"sizeWhenDone": 100},                    # 删选前校验过整包
    {"haveValid": 299},
    {"haveUnchecked": 1},
    {"leftUntilDone": 1},
    {"sizeWhenDone": None},
    {"haveValid": None},
    {"haveUnchecked": None},
    {"totalSize": 0, "sizeWhenDone": 0, "haveValid": 0},
])
def test_selection_complete_is_not_whole_torrent(changes):
    assert not plugin.IYUUAutoSeed._IYUUAutoSeed__tr_complete(tr("a" * 40, **changes))


@pytest.mark.parametrize("offline", [False, True])
def test_partial_sources_are_still_held_and_other_downloaders_still_run(monkeypatch, offline):
    a, b, c, d, e = (x * 40 for x in "abcde")
    archive = SimpleNamespace(type="transmission", name="tr", instance=Mock())
    flow = SimpleNamespace(type="qbittorrent", name="flow", instance=Mock())
    # 未标“非全”的部分选集、正常全选、手动暂停、排队做种。
    rpc = archive.instance.trc.get_torrents
    rpc.return_value = [tr(a, sizeWhenDone=100, haveValid=100), tr(b), tr(c, status=0), tr(d, status=5)]
    if offline:
        rpc.side_effect = TimeoutError()
    flow.instance.get_completed_torrents.return_value = [
        SimpleQb(hash=e, name="Other", tags="", save_path="/other", completed=200, total_size=200)
    ]
    p = plugin.IYUUAutoSeed()
    monkeypatch.setattr(type(p), "service_infos", {"tr": archive, "flow": flow})
    monkeypatch.setattr(plugin, "Inventory", Mock())
    monkeypatch.setattr(plugin, "DownloaderHelper", Mock())
    for method in ("report_sids", "persist_cache", "escalate_site_failures", "build_result_message",
                   "cache_hit", "retry_blocked", "seed_torrents"):
        monkeypatch.setattr(p, "_IYUUAutoSeed__" + method, Mock(return_value=False))
    p.check_recheck = Mock()
    p.iyuu_helper = Mock()
    p._hash_names = {}
    p._event = Event()
    p._IYUUAutoSeed__run_auto_seed()
    calls = p._IYUUAutoSeed__seed_torrents.call_args_list
    rpc.assert_called_once()
    assert {"sizeWhenDone", "haveValid", "haveUnchecked", "totalSize", "name"} <= set(rpc.call_args.kwargs["arguments"])
    assert "files" not in rpc.call_args.kwargs["arguments"]
    archive.instance.get_completed_torrents.assert_not_called()
    assert [call.kwargs["service"].name for call in calls] == (["flow"] if offline else ["tr", "flow"])
    assert [item["hash"] for item in calls[-1].kwargs["hash_strs"]] == [e]
    if not offline:
        assert calls[0].kwargs["completed_hashes_downloader"] == {a, b, d}
        assert [item["hash"] for item in calls[0].kwargs["hash_strs"]] == [b, d]
        assert p.skipped == 1
    for dl in (archive, flow):
        dl.instance.start_torrents.assert_not_called()
        dl.instance.delete_torrents.assert_not_called()
        dl.instance.add_torrent.assert_not_called()


class SimpleQb(dict):
    __getattr__ = dict.__getitem__
