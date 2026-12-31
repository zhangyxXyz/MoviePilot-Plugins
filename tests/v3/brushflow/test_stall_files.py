"""只用临时目录和下载器替身验证停滞文件的归属。"""
import json
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from app.plugins.brushflow import stall_files as cleanup


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    base = tmp_path / 'flow'
    for folder in ('complete', 'incomplete'):
        (base / folder).mkdir(parents=True)
    part = base / 'incomplete' / 'movie.!qB'
    part.write_bytes(b'12345')
    row = dict(hash='a' * 40, added_on=1, state='stoppedDL', save_path='/dl/complete',
               download_path='/dl/incomplete', content_path='/dl/incomplete/movie',
               progress=0.5, amount_left=5, completed=5, completion_on=-1, total_size=10)
    file = dict(name='movie', size=10, progress=0.5, priority=1)
    qb = Mock()
    qb.app_preferences.return_value = dict(temp_path_enabled=True, incomplete_files_ext=True)
    qb.torrents_info.return_value = [row]
    qb.torrents_files.return_value = [file]
    flow = NS(name='Flow', type='qbittorrent', instance=NS(qbc=qb, is_inactive=lambda:False),
              config=NS(path_mapping=[(str(base), '/dl')]))
    tr = Mock()
    tr.get_session.return_value = {'incomplete-dir-enabled': True, 'incomplete-dir': '/tr/flow/incomplete'}
    tr.get_torrents.return_value = []
    transmission = NS(name='TR', type='transmission', instance=NS(trc=tr, is_inactive=lambda:False),
                      config=NS(path_mapping=[(str(tmp_path), '/tr')]))
    peers = {'TR': transmission, 'Flow': flow}
    helper = Mock()
    helper.get_configs.return_value = peers
    helper.get_service.side_effect = lambda name: peers.get(name)
    monkeypatch.setattr(cleanup, 'DownloaderHelper', lambda:helper)
    args = (NS(_enabled=True), flow, row, [str(base)])
    return NS(qb=qb, tr=tr, row=row, file=file, base=base, part=part, args=args, peers=peers)


def test_reclaim_one_exact_file_only(fixture):
    d = fixture
    other = d.part.parent / 'extra.nfo'
    other.write_bytes(b'unknown')
    proof = json.loads(json.dumps(cleanup.prove_files(*d.args)))
    assert proof == cleanup.prove_files(*d.args)
    with pytest.raises(ValueError):
        cleanup.purge_files(*d.args, proof)
    d.qb.torrents_info.return_value = []
    assert cleanup.purge_files(*d.args, proof) == 1
    assert not d.part.exists() and other.exists()
    d.qb.torrents_delete.assert_not_called()


def test_zero_bytes_no_file(fixture):
    d = fixture
    d.part.unlink()
    d.file['progress'] = 0
    d.row.update(completed=0, amount_left=10, progress=0)
    proof = cleanup.prove_files(*d.args)
    d.qb.torrents_info.return_value = []
    assert cleanup.purge_files(*d.args, proof) == 0


def test_without_temporary_extension(fixture):
    d = fixture
    d.qb.app_preferences.return_value.update(temp_path_enabled=False, incomplete_files_ext=False)
    d.row.update(download_path='', content_path='/dl/complete/movie')
    dest = d.base / 'complete' / 'movie'
    d.part.rename(dest)
    proof = cleanup.prove_files(*d.args)
    d.qb.torrents_info.return_value = []
    assert cleanup.purge_files(*d.args, proof) == 1
    assert not dest.exists()


@pytest.mark.parametrize('stage', ['before', 'after'])
@pytest.mark.parametrize('other', ['same_qb', 'tr', 'tr_temp', 'tr_suffix', 'offline', 'unmapped',
                                  'symlink', 'hardlink', 'duplicate', 'part', 'other_save', 'mount'])
def test_other_owners_or_uncertainty_always_protect(fixture, stage, other):
    d = fixture
    proof = None
    if stage == 'after':
        proof = cleanup.prove_files(*d.args)
        d.qb.torrents_info.return_value = []
    if other == 'same_qb':
        d.qb.torrents_info.return_value.append(dict(d.row, hash='b'*40, tags='辅种'))
        d.qb.torrents_files.side_effect = lambda torrent_hash: [
            d.file if torrent_hash == d.row['hash'] else dict(d.file, priority=0)]
    elif other.startswith('tr'):
        directory = '/tr/flow/complete' if other == 'tr_temp' else '/tr/flow/incomplete'
        f = dict(name='movie.!qB' if other == 'tr_suffix' else 'movie', wanted=False)
        d.tr.get_torrents.return_value = [
            dict(hashString='c'*40, addedDate=3, downloadDir=directory, files=[f],
                 leftUntilDone=1 if other == 'tr_temp' else 0)]
    elif other == 'offline':
        d.tr.get_torrents.side_effect = TimeoutError
    elif other == 'unmapped':
        d.peers['TR'].config.path_mapping = []
    elif other == 'symlink':
        original = d.part.with_name('original')
        d.part.rename(original)
        d.part.symlink_to(original)
    elif other == 'hardlink':
        d.part.with_name('library').hardlink_to(d.part)
    elif other == 'mount':
        (d.base / 'complete').rmdir()
    else:
        loc = {'duplicate': d.part.parent / 'movie', 'part': d.part.parent / 'movie.part',
               'other_save': d.base / 'complete' / 'movie'}[other]
        loc.write_bytes(b'extra')
    with pytest.raises(ValueError):
        if proof is None:
            cleanup.prove_files(*d.args)
        else:
            cleanup.purge_files(*d.args, proof)
    assert d.part.read_bytes() == b'12345'


@pytest.mark.parametrize('change', ['same_hash', 'replace', 'size', 'identity', 'stopped', 'empty_proof'])
def test_retirement_does_not_authorize_later_changes(fixture, change):
    d = fixture
    proof = cleanup.prove_files(*d.args)
    d.qb.torrents_info.return_value = []
    if change == 'same_hash':
        d.qb.torrents_info.return_value.append(dict(d.row, added_on=2))
    elif change == 'replace':
        d.part.rename(d.part.with_name('old'))
        d.part.write_bytes(b'54321')
    elif change == 'size':
        d.part.write_bytes(b'123456')
    elif change == 'identity':
        proof['added'] = 2
    elif change == 'stopped':
        d.args[0]._enabled = False
    elif change == 'empty_proof':
        proof = None
    with pytest.raises(ValueError):
        cleanup.purge_files(*d.args, proof)
    assert d.part.exists()


@pytest.mark.parametrize('change', ['zero_priority', 'escape', 'absolute', 'content_path', 'missing',
                                    'size', 'progress', 'outside', 'temp', 'active', 'unknown_ext'])
def test_ambiguous_target_cannot_be_retired(fixture, change):
    d = fixture
    if change == 'zero_priority':
        d.file['priority'] = 0
    elif change in ('escape', 'absolute'):
        d.file['name'] = '../movie' if change == 'escape' else '/movie'
    elif change == 'content_path':
        d.row['content_path'] = '/dl/unknown/movie'
    elif change == 'missing':
        d.part.unlink()
    elif change == 'size':
        d.row['total_size'] = 99
    elif change == 'progress':
        d.file['progress'] = float('nan')
    elif change == 'outside':
        d.args[-1][:] = [str(d.base / 'complete')]
    elif change == 'temp':
        d.row.pop('download_path')
    elif change == 'active':
        d.row['state'] = 'downloading'
    elif change == 'unknown_ext':
        d.part.rename(d.part.with_name('movie'))
    with pytest.raises(ValueError):
        cleanup.prove_files(*d.args)


@pytest.mark.parametrize('conflict', [False, True])
def test_whole_manifest_checked_before_first_removal(fixture, conflict):
    d = fixture
    folder = d.part.parent / 'pack'
    folder.mkdir()
    partial, full = folder / 'movie.!qB', folder / 'extra'
    d.part.rename(partial)
    full.write_bytes(b'123')
    d.row.update(total_size=13, completed=8, content_path='/dl/incomplete/pack')
    d.file['name'] = 'pack/movie'
    d.qb.torrents_files.return_value.append(dict(name='pack/extra', size=3, progress=1, priority=4))
    proof = cleanup.prove_files(*d.args)
    d.qb.torrents_info.return_value = []
    if conflict:
        partial.write_bytes(b'changed')
        with pytest.raises(ValueError):
            cleanup.purge_files(*d.args, proof)
        assert full.exists() and partial.exists()
    else:
        assert cleanup.purge_files(*d.args, proof) == 2
        assert folder.is_dir() and not partial.exists() and not full.exists()


def test_partial_first_piece_before_rounding(fixture):
    d = fixture
    d.file['progress'] = 0
    assert str(d.part) in cleanup.prove_files(*d.args)['files']


def test_single_file_inside_package(fixture):
    d = fixture
    folder = d.part.parent / 'pack'
    folder.mkdir()
    d.part.rename(folder / 'movie.!qB')
    d.file['name'] = 'pack/movie'
    d.row.update(root_path='/dl/incomplete/pack', content_path='/dl/incomplete/pack/movie')
    proof = cleanup.prove_files(*d.args)
    d.qb.torrents_info.return_value = []
    assert cleanup.purge_files(*d.args, proof) == 1


@pytest.mark.parametrize('case', ['stale', 'wrong_root', 'not_owned', 'wrong_directory', 'no_bytes'])
def test_preexisting_files_not_owned_by_task(fixture, case, monkeypatch):
    d = fixture
    if case == 'stale':
        d.row['added_on'] = d.part.stat().st_mtime_ns // 1_000_000_000 + 100
    elif case == 'wrong_root':
        d.row['root_path'] = '/dl/incomplete/unknown'
    elif case == 'not_owned':
        monkeypatch.setattr(cleanup, 'download_references', lambda *a, **k: (set(), True))
    elif case == 'wrong_directory':
        d.row.update(content_path='/dl/complete/movie')
        d.part.rename(d.base / 'complete' / d.part.name)
    elif case == 'no_bytes':
        d.qb.app_preferences.return_value.update(incomplete_files_ext=False)
        d.part.rename(d.part.with_name('movie'))
        d.row.update(completed=0, progress=0, amount_left=10)
        d.file.update(progress=0)
    with pytest.raises(ValueError):
        cleanup.prove_files(*d.args)


def test_new_hash_after_inventory_protects_data(fixture):
    d = fixture
    proof = cleanup.prove_files(*d.args)
    d.qb.torrents_info.side_effect = [[], [], [dict(d.row, hash='d'*40)]]
    with pytest.raises(ValueError):
        cleanup.purge_files(*d.args, proof)
    assert d.part.exists()
