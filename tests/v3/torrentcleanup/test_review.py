"""使用本地临时文件、虚拟时钟和下载器替身，不触发网络或真实种子。"""
import base64
import copy
import time
from dataclasses import replace
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.plugins.torrentcleanup import TorrentCleanup, archive
from app.plugins.torrentcleanup.file_guard import identify, loss_reason, mapped_path
from app.plugins.torrentcleanup.gateway import Snapshot
from app.plugins.torrentcleanup.hr_labels import protection
from app.plugins.torrentcleanup.manifests import Manifest, inspect_files, tr_blocks
from app.plugins.torrentcleanup.models import ReviewSettings
from app.plugins.torrentcleanup.patrol import changed, patrol
from app.plugins.torrentcleanup.policy import Torrent


@pytest.mark.parametrize('values', [
    {'archive_enabled': True}, {'archive_target': 'TR', 'downloaders': ['QB'], 'archive_enabled': True},
    {'archive_roots': ['/']}, {'archive_roots': ['/media/../video']},
    {'patrol_enabled': True}, {'archive_cron': 'oops'}, {'patrol_cron': '-1 * * * *'},
    {'retire_task': True, 'reclaim_files': True}, {'grace_hours': 23}, {'pause_minutes': 0},
    {'mappings': [{'downloader': 'TR', 'source': '/media', 'target': '/data'}] * 2},
])
def test_bad_scope(values):
    with pytest.raises(ValidationError):
        ReviewSettings(**values)


def sample(name='TR', h='a'*40, state='6', sid=2, tags=('转移做种',)):
    t = Torrent(name, h, '测试', frozenset({sid}), True, True, True, 900000,
                2, 100, frozenset(tags), False)
    return Snapshot(t, '/downloads', {sid: [{'success': True, 'time': 99000}]},
                    [], client_state=state, added_at=12345, downloaded=100, upload_speed=0)


def test_replay_two_pairs_eleven_paused_and_transient_states():
    flow = [sample('Flow', f'{i:040x}', 'stoppedUP', tags=('辅种',)) for i in range(11)]
    for i in (50, 51):
        flow.append(sample('Flow', f'{i:040x}', 'queuedUP', tags=('刷流',)))
    tr = [sample(h=f'{i:040x}') for i in (50, 51)]
    more = [sample('Flow', f'{i:040x}', state, tags=('辅种',))
            for i, state in enumerate(('checkingUP', 'stalledUP', 'queuedUP', 'stoppedUP'), 13)]
    more[-1].added_at = 99950
    rows = {'TR': tr, 'Flow': flow + more}
    manifest = Manifest(files={'a': (1, 2)}, wanted={'a'}, mapped=True, selected_complete=True, pieces=True, count=1)
    gw = SimpleNamespace(snapshot=lambda name, **kw: rows[name], inspect=lambda row, **kw: manifest)
    cfg = ReviewSettings(downloaders=['TR', 'Flow'], all_sites=True)
    result = patrol(gw, cfg, 100000, lambda: False)
    kinds = [item['kind'] for item in result['items']]
    assert kinds.count('完整但暂停') == 11 and kinds.count('重复持有') == 2 and len(kinds) == 13
    assert '排队' in result['items'][0]['ends'][0]['state']
    now = copy.deepcopy(result)
    now['items'][0]['ends'][0]['announce_at'] = 111111
    assert not changed(result, now)
    now['items'][0]['ends'][0]['state'] = '暂停'
    assert len(changed(result, now)) == 1


def test_cross_site_and_unknown_mount():
    rows = {'TR': sample(), 'Flow': sample('Flow', state='stoppedUP', sid=3, tags=())}
    rows['Flow'].downloaded = 0
    report = Manifest(files={'a': (1, 2)}, wanted={'a'}, mapped=True, selected_complete=True, pieces=False, count=2)
    gw = SimpleNamespace(snapshot=lambda n, **kw: [rows[n]], inspect=lambda row, **kw: report)
    cfg = ReviewSettings(downloaders=['TR', 'Flow', 'offline'], all_sites=True)
    result = patrol(gw, cfg, 100000, lambda: False)
    assert {i['kind'] for i in result['items']} == {'来源待核实', '缺块或选集'}
    assert result['errors']
    report.mapped = False
    result = patrol(gw, cfg, 100000, lambda: False)
    assert [i['kind'] for i in result['items']] == ['文件待核验']
    cfg.all_sites = False
    assert not patrol(gw, cfg, 100000, lambda: False)['items']


def test_file_map_identity_ignored_unselected_and_temporary(tmp_path):
    root = tmp_path.resolve()
    (root / 'a').write_bytes(b'abc')
    (root / 'b.!qB').write_bytes(b'X')
    entries = [dict(name=name, size=3, complete=True, wanted=name == 'a') for name in ('a', 'b')]
    mapping = [(str(root), '/client')]
    result = inspect_files(entries, '/client', mapping, pieces=True)
    assert result.mapped and result.temporary and result.selected_complete and not result.full
    assert 'path:' + str(root / 'b.!qB') in result.references
    identity = identify(root / 'a', [root])
    assert not loss_reason(root / 'a', [root], identity, set(), True)
    assert loss_reason(root / 'a', [root], identity, result.references, True)
    assert loss_reason(root / 'a', [root], identity, set(), False)
    (root / 'copy').hardlink_to(root / 'a')
    assert loss_reason(root / 'a', [root], identify(root / 'a', [root]), set(), True)
    with pytest.raises(ValueError):
        mapped_path('/client', '../bad', mapping)
    with pytest.raises(ValueError):
        mapped_path('/client', 'a', mapping + [('/other', '/client')])


@pytest.mark.parametrize('raw,expected', [(b'\xff\x80', True), (b'\xff\x00', False), (b'', None)])
def test_pieces(raw, expected):
    assert tr_blocks({'pieces': base64.b64encode(raw), 'pieceCount': 9}) is expected


def test_review_job_defaults_and_dispatch():
    plugin = TorrentCleanup()
    plugin.init_plugin({})
    assert not plugin._settings().review.retire_task
    assert not plugin._settings().review.reclaim_files
    cfg = dict(patrol_enabled=True, archive_enabled=True, archive_target='TR', downloaders=['TR'], all_sites=True)
    plugin.init_plugin({'enabled': True, 'review': cfg})
    assert [j['func_kwargs'] for j in plugin.get_service()] == [
        {'kind': 'patrol', 'scheduled': True}, {'kind': 'archive', 'scheduled': True}]


def test_hr_consumer(monkeypatch):
    import app.sdk.plugin as sdk
    row = sample()
    allow = dict(can_pause=True, fresh=True, valid_until=time.time()+60, reclaim_until=time.time()+60)

    def call(*args):
        assert args == ('HitAndRun', 'assessment', 'TR', 'a'*40, 12345, [2])
        return allow

    monkeypatch.setattr(sdk, 'PluginManager', lambda: SimpleNamespace(run_plugin_method=call))
    assert protection(row, True, set())
    assert not protection(row, True, set(), pause=True)
    allow.update(can_pause=False, can_transfer=True)
    assert protection(row, True, set())
    allow.update(can_reclaim=True, can_transfer=False)
    assert not protection(row, True, set())
    assert protection(row, True, set(), pause=True)
    assert protection(row, True, set(), require_exempt=True)
    allow.update(exempt=True)
    assert not protection(row, True, set(), require_exempt=True)
    assert protection(row, False, set(), require_exempt=True)
    row.torrent = replace(row.torrent, tags=frozenset({'转移待上报'}))
    assert protection(row, True, set(), require_exempt=True)


@pytest.mark.parametrize('delta', [
    {'fresh': False}, {'fresh': 1}, {'valid_until': 0}, {'valid_until': float('nan')},
    {'reclaim_until': 0}, {'reclaim_until': float('inf')}, {'reclaim_until': None},
    {'can_reclaim': 1}, {'can_reclaim': False}, {'exempt': 1},
])
def test_invalid_reclaim_proof_never_clears_orphan(monkeypatch, delta):
    import app.sdk.plugin as sdk
    result = dict(fresh=True, exempt=True, can_reclaim=True, valid_until=time.time()+60,
                  reclaim_until=time.time()+60)
    result.update(delta)
    monkeypatch.setattr(sdk, 'PluginManager', lambda: SimpleNamespace(run_plugin_method=lambda *a: result))
    assert protection(sample(), True, set(), require_exempt=True)


@pytest.fixture
def scene(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    old, new, lib = root / 'old.mp4', root / 'new.mp4', root / 'library.mp4'
    old.write_bytes(b'old')
    new.write_bytes(b'updated')
    lib.hardlink_to(new)
    now = [100000]
    monkeypatch.setattr(archive.time, 'time', lambda: now[0])
    record = {'old_hash': 'a'*40, 'new_hash': 'b'*40, 'media_key': 'movie/1/normal',
              'verified_at': 90000, 'files': [{'old_path': str(old), 'new_path': str(new),
                                               'library_path': str(lib), 'episode': '1'}]}
    record['files'][0].update(old_stamp=list(identify(old, [root])[:4]), new_stamp=list(identify(new, [root])[:4]))
    data = {'verified_upgrades': {'first': record}}
    rows = [sample(), sample(h='b'*40)]
    for row in rows:
        row.idle_peers, row.download_speed = True, 0
        row.started_at, row.completed_at = 13000, 14000
        row.trackers[2][0].update(announced=True, timed_out=False)
    actions = []
    refs = set()
    def snapshot(name, hashes):
        answer = [row for row in rows if row.torrent.hash in hashes and row.torrent.hash not in actions]
        for row in answer:
            row.trackers[2][0]['time'] = now[0] - 5
        return answer
    def inspect(row, blocks):
        path = old if row is rows[0] else new
        return Manifest(files={str(path): identify(path, [root])}, wanted={str(path)},
                        mapped=True, selected_complete=True, count=1)
    def remove(torrent, action):
        assert action == 'delete' and data['archive_receipts']['first']['status'] == 'requested'
        actions.append(torrent.hash)
        return True
    gw = SimpleNamespace(snapshot=snapshot, inspect=inspect, references=lambda *args: (refs, True),
                         apply=remove, confirm=lambda *args: True)
    cfg = ReviewSettings(archive_target='TR', downloaders=['TR'], all_sites=True,
                         archive_enabled=True, retire_task=True, reclaim_files=True, archive_roots=[str(root)])
    def run(automatic=False):
        instance = archive.Archive(gw, cfg, lambda k, **kw: copy.deepcopy(data.get(k)),
                                   lambda k, v: data.update({k: copy.deepcopy(v)}), lambda: False)
        return instance.scan(automatic=automatic)
    return SimpleNamespace(**locals())


def test_timer_recheck_and_idempotent_recovery(scene):
    s = scene
    first = s.run(True)['items'][0]
    assert first['due'] == s.now[0] + 86400
    s.now[0] += 86399
    assert s.run(True)['items'][0]['kind'] == '宽限期'
    s.now[0] += 1
    assert s.run(True)['items'][0]['bytes'] == 3
    assert not s.actions and s.old.exists()
    s.run(False)
    assert not s.actions
    after = s.run(True)
    assert after['items'][0]['kind'] == '操作回执', after
    assert not s.old.exists() and s.new.read_bytes() == s.lib.read_bytes() == b'updated'
    s.run(True)
    assert s.actions == ['a'*40]


@pytest.mark.parametrize('hold', ['shared', 'old_link', 'hr', 'manual', 'rollback', 'partial', 'stopped',
                                  'unconfirmed', 'changed', 'during', 'unknown', 'missing', 'no_identity'])
def test_recheck_protects_old_data(scene, hold):
    s = scene
    s.run()
    s.now[0] += 86400
    s.run()
    if hold == 'shared':
        s.refs.add('path:' + str(s.old))
    elif hold == 'old_link':
        (s.root / 'archive-link').hardlink_to(s.old)
    elif hold in {'hr', 'manual'}:
        s.rows[0].torrent = replace(s.rows[0].torrent, tags=frozenset({'转移做种', 'H&R' if hold == 'hr' else '保留'}))
    elif hold == 'rollback':
        s.data['verified_upgrades'].clear()
    elif hold == 'partial':
        s.gw.inspect = lambda *args, **kwargs: replace(s.inspect(*args, **kwargs), wanted={'a', 'b'})
    elif hold == 'stopped':
        s.rows[1].client_state = '0'
    elif hold == 'unconfirmed':
        s.gw.confirm = lambda *args: False
    elif hold == 'changed':
        s.new.write_bytes(b'newer')
    elif hold == 'during':
        def during(*args):
            s.refs.add('path:' + str(s.old))
            return True
        s.gw.confirm = during
    elif hold == 'unknown':
        s.rows[0].torrent = replace(s.rows[0].torrent, hr=None)
    elif hold == 'missing':
        s.lib.unlink()
    elif hold == 'no_identity':
        s.record['media_key'] = ''
    s.run(True)
    assert s.old.read_bytes() == b'old'
    if hold not in {'unconfirmed', 'during'}:
        assert not s.actions


@pytest.mark.parametrize('shared', ['path', 'inode', 'unavailable'])
def test_archive_waits_for_two_consecutive_clear_reference_checks(scene, shared):
    s = scene
    s.run()
    s.now[0] += 86401
    s.run(True)
    if shared == 'path':
        s.refs.add('path:' + str(s.old))
    elif shared == 'inode':
        st = s.old.stat()
        s.refs.add(f'inode:{st.st_dev}:{st.st_ino}')
    else:
        s.gw.references = lambda *_: (set(), False)
    held = s.run(True)['items'][0]
    assert held['kind'] == '保留' and not s.actions and s.old.exists()
    s.gw.references = lambda *_: (set(), True)
    s.run(True)
    assert not s.actions and s.old.exists()
    s.run(True)
    assert s.actions == [s.record['old_hash']] and not s.old.exists()


def test_archive_task_only_keeps_shared_files(scene):
    s = scene
    s.cfg.reclaim_files = False
    s.refs.add('path:' + str(s.old))
    s.run()
    s.now[0] += 86401
    s.run(True)
    assert not s.actions
    s.run(True)
    assert s.actions == [s.record['old_hash']]
    assert s.old.read_bytes() == b'old' and s.lib.samefile(s.new)


@pytest.mark.parametrize('field,value', [
    ('idle_peers', False), ('upload_speed', 1), ('download_speed', 1),
    ('upload_speed', None), ('download_speed', None),
])
def test_archive_has_to_confirm_idle_old_seed(scene, field, value):
    s = scene
    s.run()
    s.now[0] += 86401
    s.run()
    setattr(s.rows[0], field, value)
    s.run(True)
    assert not s.actions and s.old.exists() and s.lib.samefile(s.new)


@pytest.mark.parametrize('start,done,reported,valid', [
    (90000, 91000, 92800, True), (90000, 91000, 92799, False),
    (90000, 0, 99999, True), (0, 91000, 99999, False),
    (None, 91000, 99999, False), (90000, None, 99999, False),
    (99000, 91000, 98999, False),
    (91000, 99000, 98999, False), (90000, 91000, 100001, False),
])
def test_archive_requires_recent_announce_after_start_and_completion(scene, start, done, reported, valid):
    new = scene.rows[1]
    new.started_at, new.completed_at = start, done
    new.trackers[2][0]['time'] = reported
    assert archive.positive(new, scene.now[0]) is valid


@pytest.mark.parametrize('failed_at,valid', [(98999, True), (99000, False), (99001, False)])
def test_archive_uses_last_announce_per_site(scene, failed_at, valid):
    new = scene.rows[1]
    new.trackers[2].append(dict(time=failed_at, success=False, announced=True, timed_out=True))
    assert archive.positive(new, scene.now[0]) is valid


def test_archive_loads_session_dates_even_when_duplicate_cleanup_disabled():
    from app.plugins.torrentcleanup.gateway import Gateway
    gw = object.__new__(Gateway)
    gw.review = ReviewSettings(archive_enabled=True, archive_target='TR', downloaders=['TR'], all_sites=True)
    raw = dict(hashString='a'*40, startDate=13000, doneDate=0)

    def read(arguments, ids):
        assert ids == [raw['hashString']]
        return [{k: v for k, v in raw.items() if k in arguments}]

    trc = SimpleNamespace(get_torrents=read)
    gw.service = lambda name: SimpleNamespace(type='transmission', instance=SimpleNamespace(trc=trc))
    row, = gw.snapshot('TR', hashes=[raw['hashString']])
    assert (row.started_at, row.completed_at) == (13000, 0)


@pytest.mark.parametrize('delta', [{'announced': False}, {'timed_out': True}, {'success': False}])
def test_archive_rejects_uncertain_announce(scene, delta):
    s = scene
    s.run()
    s.now[0] += 86401
    s.run()
    s.rows[1].trackers[2][0].update(delta)
    s.run(True)
    assert not s.actions and s.old.exists()


@pytest.mark.parametrize('delta,allow', [
    ({'state': 'clear'}, True), ({'state': 'released'}, True),
    ({'state': 'pending'}, False), ({'state': None}, False),
    ({'fresh': False}, False), ({'can_transfer': False}, False),
    ({'can_reclaim': False}, False), ({'reclaim_until': 186401}, False),
])
def test_archive_rechecks_old_seed_assessment_at_retirement(scene, monkeypatch, delta, allow):
    import app.sdk.plugin as sdk
    s = scene
    s.cfg.use_hr = True
    verdict = dict(fresh=True, state='clear', can_transfer=True, can_reclaim=True,
                   valid_until=190000, reclaim_until=190000)

    def call(plugin, method, *args):
        if method == 'protection_tags':
            return ['H&R']
        assert (plugin, method, *args) == ('HitAndRun', 'assessment', 'TR', s.record['old_hash'], 12345, [2])
        return verdict

    monkeypatch.setattr(sdk, 'PluginManager', lambda: SimpleNamespace(run_plugin_method=call))
    s.run()
    s.now[0] += 86401
    s.run()
    verdict.update(delta)
    s.run(True)
    assert s.actions == ([s.record['old_hash']] if allow else [])
    assert s.old.exists() is not allow and s.lib.samefile(s.new)


def test_failure_restarts_timer(scene):
    s = scene
    s.run()
    s.now[0] += 86401
    s.rows[1].trackers[2][0]['success'] = False
    s.run(True)
    s.rows[1].trackers[2][0]['success'] = True
    result = s.run(True)['items'][0]
    assert result['due'] == s.now[0] + 86400


@pytest.mark.parametrize('retire_library,reclaim', [(False, True), (True, False), (True, True)])
def test_old_library_action_is_independent(scene, retire_library, reclaim):
    s = scene
    downloads = s.root / 'downloads'
    media = s.root / 'media'
    downloads.mkdir()
    media.mkdir()
    previous = media / 'old.mp4'
    previous.hardlink_to(s.old)
    metadata = {media / 'movie.nfo': b'<movie/>', media / 'poster.jpg': b'poster'}
    for path, content in metadata.items():
        path.write_bytes(content)
    s.lib = s.lib.rename(media / 'new.mp4')
    s.record['files'][0]['library_path'] = str(s.lib)
    s.record['files'][0]['old_library'] = str(previous)
    s.cfg.library_roots = [str(media)]
    s.cfg.retire_library = retire_library
    s.cfg.reclaim_files = reclaim
    s.run()
    s.now[0] += 86401
    s.run()
    s.run(True)
    assert previous.exists() == (not retire_library)
    assert s.old.exists() == (not (reclaim and retire_library))
    assert s.lib.samefile(s.new) and s.lib.read_bytes() == b'updated'
    assert {path: path.read_bytes() for path in metadata} == metadata


def test_new_file_identity_before_first_review(scene):
    s = scene
    s.record['files'][0]['old_stamp'] = [0, 0, 0, 0]
    assert s.run()['items'][0]['kind'] == '保留'
    assert not s.data.get('archive_candidates')


def test_review_only_settings_do_not_clear_dead_tracker_history():
    from app.plugins.torrentcleanup.configuration import reconcile_config
    old = {'review': {'patrol_enabled': False}, 'tasks': [{'id':'one','name':'one'}]}
    data = {'one:a': {'first': 12345}}
    _, _, records = reconcile_config(old, {**old,'review': {'patrol_enabled':True}}, {}, data)
    assert records == data


@pytest.mark.parametrize('case', ['offline','temp','protect','paused','unknown','active','trusted'])
def test_regular_cleanup_also_validates_sources_and_files(case):
    from app.plugins.torrentcleanup.engine import Engine
    from app.plugins.torrentcleanup.models import CleanupTask
    row = sample()
    row.download_speed = 0
    if case == 'protect':
        row.torrent = replace(row.torrent, tags=frozenset({'保留'}))
    elif case == 'unknown':
        row.torrent = replace(row.torrent, tags=frozenset())
    elif case == 'active':
        row.upload_speed = 50
    elif case == 'paused':
        row.client_state = '0'
    gateway = SimpleNamespace(
        review=ReviewSettings(), inspect=lambda *a, **kw: Manifest(mapped=True, temporary=case=='temp', selected_complete=True),
        task_references=lambda *a: None if case=='offline' else [('Flow','b'*40)])
    test = Engine(gateway, lambda _:None, lambda *args:None, lambda:False)
    task = CleanupTask(id='a',name='a',downloader='TR',site_ids=[2],action='delete',protect_tags=[])
    decision, _ = test.assess(task,row,{},{})
    assert decision.eligible is (case == 'trusted')
    if decision.eligible:
        assert any('Flow' in msg for msg in decision.reasons)


def test_gateway_never_asks_the_client_to_erase_data():
    from app.plugins.torrentcleanup.gateway import Gateway
    from unittest.mock import MagicMock

    api = MagicMock()
    api.delete_torrents.return_value = True
    gateway = object.__new__(Gateway)
    gateway.service = lambda _: SimpleNamespace(instance=api)
    with pytest.raises(ValueError):
        gateway.apply(sample().torrent, 'deletefile')
    assert not api.delete_torrents.called
    assert gateway.apply(sample().torrent, 'delete')
    api.delete_torrents.assert_called_once_with(delete_file=False, ids=['a'*40])


def test_archive_names_and_size_only_check_wanted_files(tmp_path):
    from app.plugins.torrentcleanup.manifests import archive_mismatch
    root = tmp_path.resolve()
    mapping = [(str(root), '/tr')]
    item = dict(files=[dict(name=f, length=4, bytesCompleted=4) for f in ('old', 'other')], wanted=[1, 0])
    assert archive_mismatch(item, '/tr', mapping)
    (root / 'old').write_bytes(b'abc')
    assert archive_mismatch(item, '/tr', mapping)
    (root / 'old').write_bytes(b'abcd')
    assert not archive_mismatch(item, '/tr', mapping)
    item['files'][0]['bytesCompleted'] = 3
    assert archive_mismatch(item, '/tr', mapping)


@pytest.mark.parametrize('mapped,complete,alerts', [(True, False, 1), (True, True, 0), (False, False, 1)])
def test_seed_silent_mismatch_requires_second_read(mapped, complete, alerts):
    row = sample()
    row.archive_files_suspect = True
    manifest = Manifest(wanted={'a'}, mapped=mapped, selected_complete=complete, count=1)
    reads = []
    def snapshot(name, **kw):
        reads.append(kw)
        return [row]
    gw = SimpleNamespace(snapshot=snapshot, inspect=lambda row, **kw: manifest)
    cfg = ReviewSettings(downloaders=['TR'], all_sites=True, archive_target='TR')
    report = patrol(gw, cfg, 100000, lambda: False)
    assert reads == [{'quick': True}, {'hashes': ['a' * 40]}]
    assert [i['kind'] for i in report['items']] == ['归档文件待核验'] * alerts


@pytest.mark.parametrize('empty', [None, {}])
def test_archive_no_confirmed_upgrade_is_normal_and_resets_candidates(scene, empty):
    scene.run()
    assert scene.data['archive_candidates']
    scene.data['verified_upgrades'] = empty
    result = scene.run(True)
    assert result == dict(total=0, errors=[], items=[])
    assert not scene.actions and not scene.data['archive_candidates']
    assert scene.old.is_file() and scene.new.is_file()


@pytest.mark.parametrize('invalid', [[], '', 0, False, ['unverified']])
def test_archive_corrupt_upgrade_records_still_warn_and_never_delete(scene, invalid):
    scene.data['verified_upgrades'] = invalid
    result = scene.run(True)
    assert result['errors'] and '格式' in result['errors'][0]
    assert not scene.actions and scene.old.is_file() and scene.new.is_file()


def test_patrol_diagnostic_change_skips_timestamps_and_raw_message_noise():
    row = sample()
    row.has_error, row.tr_error = True, 2
    row.tr_error_text = 'Tracker did not respond'
    track = row.trackers[2][0]
    track.update(success=False, timed_out=True, message='No response')
    gw = SimpleNamespace(snapshot=lambda *a, **kw: [row], inspect=lambda *a, **kw: Manifest())
    cfg = ReviewSettings(downloaders=['TR'], all_sites=True)

    def scan():
        return patrol(gw, cfg, 100000, lambda: False)

    first = scan()
    issue = first['items'][0]['ends'][0]
    assert issue['issue']['category'] == '无响应' and set(issue['announce_issues']) == {'上报超时', '无响应'}
    track.update(time=99002, message='No response (token=hidden)')
    assert not changed(first, scan())
    row.tr_error_text = 'Connection refused'
    assert len(changed(first, scan())) == 1
    issue.pop('issue')
    issue.pop('announce_issues')
    assert len(changed(first, scan())) == 1


@pytest.mark.parametrize('case,kind', [
    ('parent', 'IYUU 共享'), ('sibling', 'IYUU 共享'), ('mp', 'MoviePilot 共享'),
    ('other_client', '来源待核实'), ('multiple_sources', '来源待核实'), ('no_proof', '来源待核实'),
    ('stopped', 'IYUU 共享'), ('failed', 'IYUU 共享'), ('partial', 'IYUU 共享'),
    ('managed_conflict', '来源待核实'), ('unavailable', '来源待核实'),
])
def test_shared_zero_bytes_needs_history_not_labels(case, kind):
    main = sample('Flow', 'a'*40, state='stalledUP', tags=('刷流',))
    other = sample('Flow', 'b'*40, state='stalledUP', sid=3, tags=('已整理',))
    main.content_path = other.content_path = '/downloads/shared'
    other.downloaded = 0
    other.managed = case in {'managed_conflict', 'mp'}
    history = [SimpleNamespace(key='a'*40, value=[dict(downloader='Flow', torrents=['b'*40])])]
    if case == 'sibling':
        history[0].key = 'c'*40
    if case == 'multiple_sources':
        history.append(SimpleNamespace(key='c'*40, value=history[0].value))
    if case == 'other_client':
        history[0].value[0]['downloader'] = 'TR'
    if case in ('mp', 'no_proof', 'unavailable'):
        history.clear()
    if case == 'stopped':
        other.client_state = 'stoppedUP'
    if case == 'failed':
        other.trackers[3][0]['success'] = False
    report = Manifest(files={'a': (1, 2)}, wanted={'a'}, mapped=True, selected_complete=True,
                      count=2 if case == 'partial' else 1)

    def matches(row):
        if case == 'unavailable':
            raise RuntimeError('no credentials here')
        return case == 'mp'

    gw = SimpleNamespace(snapshot=lambda *a, **kw: [main, other], inspect=lambda *a, **kw: report,
                         matches_download=matches)
    cfg = ReviewSettings(downloaders=['Flow'], all_sites=True)
    result = patrol(gw, cfg, 100000, lambda: False, read=lambda plugin_id: history)
    item = result['items'][0]
    assert item['kind'] == kind and bool(item.get('informational')) == kind.endswith('共享')
    assert other.torrent.tags == {'已整理'} and 'credentials' not in str(result)
    extra = {'stopped': '分块待核验', 'failed': '上报待核验', 'partial': '共享文件待核验'}
    if case in extra:
        assert any(i['kind'] == extra[case] and not i.get('informational') for i in result['items'])
    if case == 'sibling':
        assert '未见原种哈希' in item['reason']
    if case == 'parent':
        assert '仍有原种哈希' in item['reason']


@pytest.mark.parametrize('change', [{}, {'date': '2020-01-01 00:00:01'}, {'date': 'invalid'},
                                    {'downloader': 'TR'}, {'torrent_site': '其他'}, {'download_hash': 'f'*40}])
def test_mp_download_provenance_exact_and_near_added_time(monkeypatch, change):
    import app.sdk.queries as sdk
    from app.plugins.torrentcleanup.gateway import Gateway
    gw = Gateway.__new__(Gateway)
    gw.sites = {2: {'name': '示例站'}}
    row = sample('Flow', 'c'*40)
    row.added_at = 1794081599
    record = dict(downloader='Flow', download_hash='c'*40, torrent_site='示例站', date='2026-11-08T04:00:03+08:00')
    def query(filters):
        assert filters == {'download_hash': 'c'*40}
        return SimpleNamespace(items=[SimpleNamespace(**{**record, **change})])
    monkeypatch.setattr(sdk, 'list_download_history', query)
    assert gw.matches_download(row) == (not change)
