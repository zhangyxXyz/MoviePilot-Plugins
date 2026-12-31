"""刷流文件回收需要遍历前后相同的下载器快照。"""
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from app.plugins.brushflow.file_guard import download_references


@pytest.fixture
def inventory(tmp_path):
    row = dict(hash='a'*40, save_path='/dl', download_path='', added_on=10, content_path='/dl/video')
    qb = Mock()
    qb.torrents_info.side_effect = [[row], [dict(row, upspeed=500)]]
    qb.app_preferences.return_value = dict(temp_path_enabled=False)
    qb.torrents_files.return_value = [dict(name='video', priority=0)]
    service = NS(type='qbittorrent', instance=NS(qbc=qb, is_inactive=lambda:False),
                 config=NS(path_mapping=[(str(tmp_path), '/dl')]))
    helper = Mock()
    helper.get_configs.return_value = {'Flow':NS(name='Flow')}
    helper.get_service.return_value = service
    return row, qb, helper


@pytest.mark.parametrize('change', ['added', 'removed', 'readded', 'moved', 'temp', 'content', 'root',
                                    'duplicate', 'missing_id', 'offline', 'prefs', 'temp_root', 'mappings', 'client', 'extra'])
def test_refuse_stale_or_ambiguous_index(inventory, tmp_path, change):
    row, qb, helper = inventory
    after = [dict(row)]
    qb.torrents_info.side_effect = [[dict(row)], after]
    if change == 'added':
        after.append(dict(row, hash='b'*40))
    elif change == 'removed':
        after.clear()
    elif change == 'duplicate':
        after.append(row)
    elif change == 'missing_id':
        after[0].pop('added_on')
    elif change == 'offline':
        qb.torrents_info.side_effect = [[row], TimeoutError()]
    elif change == 'prefs':
        qb.app_preferences.side_effect = [dict(temp_path_enabled=False), dict(temp_path_enabled=True)]
    elif change == 'temp_root':
        qb.app_preferences.side_effect = [dict(temp_path_enabled=True, temp_path=p) for p in ('/a', '/b')]
        row['amount_left'] = after[0]['amount_left'] = 0
        qb.torrents_info.side_effect = [[row], after]
    elif change == 'extra':
        helper.get_configs.side_effect = [helper.get_configs.return_value, {'Flow':NS(name='Flow'), 'TR':NS(name='TR')}]
    elif change in ('client', 'mappings'):
        first = helper.get_service.return_value
        second = NS(type=first.type, instance=first.instance, config=first.config)
        if change == 'client':
            second.instance = NS(qbc=Mock(app_preferences=qb.app_preferences), is_inactive=lambda:False)
        else:
            second.config = NS(path_mapping=[(str(tmp_path / 'other'), '/dl')])
        helper.get_service.side_effect = [first, second]
    else:
        field = dict(readded='added_on', moved='save_path', temp='download_path',
                     content='content_path', root='root_path')[change]
        after[0][field] = 11 if change == 'readded' else '/other'
    assert not download_references(helper, lambda:False, ['Flow'])[1]


def test_stable_file_does_not_repeat_manifest_query(inventory, tmp_path):
    row, qb, helper = inventory
    # 未选中文件仍需保护其临时文件。
    part = tmp_path / 'video.!qB'
    part.write_bytes(b'partial')
    refs, complete = download_references(helper, lambda:False, ['Flow'])
    assert complete and 'path:'+str(part) in refs
    assert qb.torrents_info.call_count == 2
    qb.torrents_files.assert_called_once_with(torrent_hash=row['hash'])


@pytest.mark.parametrize('change', ['rename','unreadable','stopped','same'])
def test_check_internal_file_names_before_final_list(inventory, change):
    row, qb, helper = inventory
    row['content_path']='/dl/series'
    qb.torrents_info.side_effect=[[row],[row]]
    before=[dict(name='series/a'),dict(name='series/b')]
    after={'rename':[before[0],dict(name='series/c')], 'unreadable':None}.get(change,before)
    qb.torrents_files.side_effect=[before,after]
    stopped=lambda:change=='stopped' and qb.torrents_files.call_count==1
    _, complete=download_references(helper,stopped,['Flow'])
    assert complete == (change=='same')


def test_skip_still_detects_same_hash_readded(inventory):
    row, qb, helper = inventory
    qb.torrents_info.side_effect=[[row],[dict(row,added_on=22)]]
    assert not download_references(helper,lambda:False,['Flow'],skip_name='Flow',skip_hash=row['hash'])[1]
    qb.torrents_files.assert_not_called()


@pytest.mark.parametrize('path', [None, '', 'relative', '/outside', '/dl/unmounted'])
def test_unfinished_qb_cannot_use_global_or_manual_path_if_live_path_is_unavailable(inventory, tmp_path, path):
    row, qb, helper = inventory
    row.update(download_path=path, amount_left=10)
    qb.torrents_info.side_effect = [[row], [row]]
    qb.app_preferences.return_value = dict(temp_path_enabled=True, temp_path='/dl/default')
    (tmp_path / 'default').mkdir()
    override = NS(downloader='Flow', source='/dl', target=str(tmp_path), temporary='/dl/default')
    assert not download_references(helper, lambda: False, ['Flow'], [override])[1]


def test_qb_incomplete_path_is_task_specific(inventory, tmp_path):
    row, qb, helper = inventory
    row.update(download_path='/dl/category', amount_left=10)
    qb.torrents_info.side_effect = [[row], [dict(row, amount_left=5)]]
    qb.app_preferences.return_value = dict(temp_path_enabled=True, temp_path='/unmapped-default')
    (tmp_path / 'category').mkdir()
    refs, complete = download_references(helper, lambda: False, ['Flow'])
    assert complete and 'path:' + str(tmp_path / 'category' / 'video.!qB') in refs
