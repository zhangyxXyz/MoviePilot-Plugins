"""旧版回收与清理预览使用的跨下载器文件保护。"""
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from app.plugins.torrentcleanup.file_guard import download_references


@pytest.fixture
def inventory(tmp_path):
    row = dict(hashString='b'*40, addedDate=2, downloadDir='/dl', files=[dict(name='file')],leftUntilDone=0)
    tr = Mock()
    tr.get_session.return_value = {'incomplete-dir-enabled':False}
    # transmission_rpc.Torrent 支持 get()，不支持下标读取。
    tr.get_torrents.side_effect = [[NS(get=row.get)], [NS(get=dict(row, uploadedEver=10).get)]]
    tr_service = NS(type='transmission',instance=NS(trc=tr,is_inactive=lambda:False),
                    config=NS(path_mapping=[(str(tmp_path),'/dl')]))
    service = {'TR':tr_service}
    helper = NS(get_configs=lambda **kw:{k:NS(name=k) for k in service},get_service=lambda name: service[name])
    return row,tr,helper,service


@pytest.mark.parametrize('change',['move','readd','new','removed','offline','rename','temp','shutdown','stable'])
def test_compare_two_batched_transmission_lists(inventory,change):
    row,tr,helper,service=inventory
    if change=='offline':
        tr.get_torrents.side_effect=[[row],None]
    elif change=='temp':
        tr.get_session.side_effect=[{'incomplete-dir-enabled':False},{'incomplete-dir-enabled':True}]
    elif change=='shutdown':
        service['TR'].instance.is_inactive=Mock(side_effect=[False,True])
    elif change!='stable':
        after = dict(move=[dict(row,downloadDir='/moved')],readd=[dict(row,addedDate=3)],
                     new=[row,dict(row,hashString='c'*40)],removed=[],
                     rename=[dict(row,files=[dict(name='moved')])])
        tr.get_torrents.side_effect=[[row],after[change]]
    _,complete=download_references(helper,lambda:False,['TR'])
    assert complete == (change=='stable')
    assert tr.get_torrents.call_count<=2


@pytest.mark.parametrize('change',[False,True])
def test_rescan_earlier_client_after_later_client_and_index_hard_links(inventory,tmp_path,change):
    row,tr,helper,service=inventory
    first,second=tmp_path/'file',tmp_path/'second'
    first.write_bytes(b'sample')
    second.hardlink_to(first)
    qb=Mock()
    service['QB']=NS(type='qbittorrent',instance=NS(qbc=qb,is_inactive=lambda:False),
                     config=NS(path_mapping=[(str(tmp_path),'/data')]))
    qb.app_preferences.return_value=dict(temp_path_enabled=False)
    qb.torrents_files.return_value=[dict(name='second',priority=0)]
    task=dict(hash='a'*40,added_on=2,save_path='/data',content_path='/data/second')
    qb.torrents_info.side_effect=lambda:[dict(task,added_on=7 if change and tr.get_torrents.called else 2)]
    owners={}
    refs,complete=download_references(helper,lambda:False,['TR'],owners=owners)
    assert complete is not change
    if complete:
        stat=first.stat()
        key=f'inode:{stat.st_dev}:{stat.st_ino}'
        assert key in refs
        assert owners[key]=={('TR',row['hashString']),('QB',task['hash'])}


def tr_session(root):
    from transmission_rpc.session import Session
    return Session(fields={'incomplete-dir-enabled': True, 'incomplete-dir': root})


def tr_torrent(row, left):
    from transmission_rpc import Torrent
    return Torrent(fields=dict(row, id=1, leftUntilDone=left))


@pytest.mark.parametrize('manual', [False, True])
def test_tr_uses_live_incomplete_directory_even_with_stale_manual_root(inventory, tmp_path, manual):
    row, tr, helper, _ = inventory
    tr.get_session.return_value = tr_session('/dl/incomplete')
    tr.get_torrents.side_effect = [[tr_torrent(row, 20)], [tr_torrent(row, 10)]]
    folder = tmp_path / 'incomplete'
    folder.mkdir()
    part = folder / 'file.part'
    part.write_bytes(b'partial')
    stale = tmp_path / 'old'
    stale.mkdir()
    overrides = [NS(downloader='TR', source='/dl', target=str(tmp_path), temporary='/dl/old')] if manual else []
    owners = {}
    refs, complete = download_references(helper, lambda: False, ['TR'], overrides, owners=owners)
    assert complete
    assert {'path:' + str(p) for p in (tmp_path / 'file', folder / 'file', part)} <= refs
    stat = part.stat()
    assert owners[f'inode:{stat.st_dev}:{stat.st_ino}'] == {('TR', row['hashString'])}
    if manual:
        assert 'path:' + str(stale / 'file') in refs


@pytest.mark.parametrize('root', [None, '', 'relative', '/dl/../outside', '/other', '/dl/not-mounted'])
def test_unavailable_tr_incomplete_root_is_not_replaced_by_manual_hint(inventory, tmp_path, root):
    row, tr, helper, _ = inventory
    tr.get_session.return_value = tr_session(root)
    tr.get_torrents.side_effect = [[tr_torrent(row, 5)]] * 2
    (tmp_path / 'old').mkdir()
    override = NS(downloader='TR', source='/dl', target=str(tmp_path), temporary='/dl/old')
    assert not download_references(helper, lambda: False, ['TR'], [override])[1]


@pytest.mark.parametrize('left,after,allowed', [(0, 0, True), (0, 10, False), (None, None, False),
                                                 (-1, -1, False), (False, False, False)])
def test_tr_complete_tasks_do_not_require_unmapped_incomplete_root(inventory, left, after, allowed):
    row, tr, helper, _ = inventory
    tr.get_session.return_value = tr_session('/unmapped')
    tr.get_torrents.side_effect = [[tr_torrent(row, left)], [tr_torrent(row, after)]]
    assert download_references(helper, lambda: False, ['TR'])[1] is allowed
