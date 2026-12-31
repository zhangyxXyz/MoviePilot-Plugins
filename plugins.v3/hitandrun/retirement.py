"""失效退种专用的只读考核检查。此处的许可不能用于转移、暂停或删文件。"""

import hashlib
import math
import re
import time


def _timestamp(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def _ttl(cfg, rule):
    ttl = rule.get('ttl_minutes')
    if ttl is None:
        ttl = cfg.get('defaults', {}).get('ttl_minutes')
    return 30 if ttl is None else ttl


def _personal(cfg, rule, site, cache, added, now):
    """核对助手扫描时绑定的账号。凭据及指纹均不返回或持久化。"""
    account, adapter = rule.get('account_id'), rule.get('adapter')
    if (rule.get('mode') not in ('prefer', 'only') or not adapter
            or not re.fullmatch(r'[1-9][0-9]{0,19}', account or '')
            or not site.get('cookie') or not site.get('url') or site.get('is_active', True) is not True):
        return False
    binding = (rule['site_id'], adapter, account, site['url'], site['cookie'])
    if (cache.get('binding') != hashlib.sha256(repr(binding).encode()).hexdigest()
            or cache.get('account_id') != account or cache.get('adapter') != adapter
            or cache.get('login') or cache.get('error')):
        return False
    ttl = _ttl(cfg, rule)
    times, completed = cache.get('negative_checked', {}), cache.get('completed_round')
    # 所有路径都要求新鲜、已结束的整轮记录，不能用通过上一轮的标记掩盖本轮翻页中。
    if (type(ttl) is not int or not 1 <= ttl <= 1440
            or not _timestamp(completed) or not added <= completed <= now or now - completed >= ttl * 60
            or cache.get('cursor') != ['pending', 0] or cache.get('resolutions')
            or sorted(cache.get('categories', [])) != ['failed', 'pardoned', 'passed', 'pending']
            or not isinstance(cache.get('rows'), dict)
            or not all(_timestamp(times.get(k)) and added <= times[k] <= completed
                       and now - times[k] < ttl * 60 for k in ('failed', 'pending'))):
        return False
    if rule.get('detection') == 'detail':
        # 详情模式允许已完整核验的空表，非空时必须已有个人记录样本。
        return cache.get('personal_verified') is True and (not cache['rows'] or cache.get('tested') is True)
    return cache.get('tested') is True


def _compatible_detail(rule, cache, h, tid, added, now):
    """有效正常详情和失效回执互相冲突。只允许无记录、明确失效或已过期的无标详情。"""
    details = cache.get('details', {})
    if h not in details:
        return True
    detail = details[h]
    at = detail.get('at')
    if detail.get('tid', tid) != tid or not _timestamp(at) or not added <= at <= now:
        return False
    if 'marker' in detail:
        hours = rule.get('detail_ttl_hours', 168)
        return (detail['marker'] is False and detail.get('tid') == tid and not detail.get('error')
                and type(hours) is int and hours > 0 and now - at >= hours * 3600)
    # 2.2 的详情缺失记录没有状态码。未知错误或格式变化均拒绝。
    return detail.get('error') == '本站详情不可用，可能已删除、移出列表或编号无效'


def _passed(cache, detail, record, sid, tid, now, ttl):
    """只接受助手本次使用的唯一同账号、同种子、同次考核的肯定回执。"""
    group = cache['rows'].get(tid, {})
    if len(group) != 1 or record.get('torrent_ids') != {str(sid): tid}:
        return False
    (hr_id, proof), = group.items()
    added = record.get('origin_added_at') or record['added_at']
    at, completed = proof.get('checked_at'), proof.get('completed_at')
    return (bool(re.fullmatch(r'[1-9][0-9]{0,19}', hr_id)) and proof.get('id') == hr_id
            and proof.get('torrent_id') == tid and proof.get('status') in ('passed', 'exempt', 'pardoned')
            and detail.get('online') == proof['status'] and detail.get('checked_at') == at
            and all(_timestamp(ts) for ts in (added, at, completed))
            and added <= record['added_at'] and added <= completed <= at <= cache['completed_round']
            and now - at < ttl * 60)


def _check(helper, downloader, torrent_hash, added_at, site, tid, tags, now):
    sid = site['id']
    if (type(sid) is not int or sid <= 0 or not re.fullmatch(r'[1-9][0-9]{0,18}', tid)
            or not re.fullmatch(r'[a-f0-9]{40}(?:[a-f0-9]{24})?', torrent_hash)
            or not _timestamp(added_at) or added_at > now):
        return False, '本次任务或站点身份不明确', ''
    cfg = helper._config.model_dump()
    pending = cfg['pending_tag']
    locked = {cfg['confirmed_tag'], 'H&R', *cfg['tag_aliases']}
    hits = set(tags) & (locked | {pending, 'H&R待核验'})
    if hits and (hits != {pending} or pending in locked):
        return False, '命中考核保护标签', ''
    if not cfg['enabled'] or not any(
            t['downloader'] == downloader and t.get('enabled', True)
            and (t.get('site_ids') is None or sid in t['site_ids']) for t in cfg.get('tasks', [])):
        return False, '助手未启用或不检查该下载器和站点', ''
    rule, = [s for s in cfg['sites'] if s['site_id'] == sid]
    if not (rule.get('apply_tags') if rule.get('apply_tags') is not None
            else cfg.get('defaults', {}).get('apply_tags', False)):
        return False, '助手未授权共享本站结论', ''
    ref = f'{downloader}:{torrent_hash}'
    cache = helper.get_data('site_checks')[str(sid)]
    if not _personal(cfg, rule, site, cache, added_at, now):
        return False, '本人考核记录过期、未核全或账号不符', ''
    if not _compatible_detail(rule, cache, torrent_hash, tid, added_at, now):
        return False, '助手详情证据冲突或无法核验', ''
    account = rule['account_id']
    record = helper.get_data('records').get(ref)
    if not record:
        return False, '缺少本次任务的助手记录', ''
    if (record.get('downloader') != downloader or record.get('hash') != torrent_hash
            or record.get('added_at') != added_at or record.get('site_ids') != [sid]
            or record.get('absent') is not False or record.get('identity_conflict')
            or record.get('legacy_review') or record.get('error') or record.get('restrictions')
            or record.get('history_exempt') or record.get('would_add') or record.get('would_remove')
            or record.get('state') not in ('unknown', 'released', 'clear')
            or record.get('torrent_ids', {}) not in ({}, {str(sid): tid})
            or set(record.get('owned', [])) != hits
            or set(record.get('tags', [])) != set(tags)):
        return False, '任务记录、保护标签归属或旧考核未核实', ''
    detail, = record['details']
    if (detail.get('site_id') != sid or detail.get('account_id') != account
            or detail.get('zero_reseed') and detail.get('torrent_id') != tid
            or detail.get('state') != record['state'] or detail.get('apply') is not True
            or detail.get('exempt') or detail.get('online') in ('pending', 'failed') or detail.get('marker') is True):
        return False, '个人记录与任务不一致或仍有考核', ''
    # 重启、锁忙、过期及尚未扫描同样会返回 unknown，不能将服务拒绝当成本人无记录。
    verdict = helper.assessment(downloader, torrent_hash, added_at, [sid])
    if (not isinstance(verdict, dict) or verdict.get('fresh') is not True
            or not _timestamp(verdict.get('valid_until')) or verdict['valid_until'] <= now
            or verdict.get('exempt') or verdict.get('state') != record['state'] or ref in (helper.get_data('events') or {})):
        return False, '助手未返回本次有效核验或有新事件待核对', ''
    transferable = record['state'] in ('clear', 'released')
    if (verdict.get('can_transfer') is not transferable or record.get('can_transfer') is not transferable
            or transferable and hits):
        return False, '助手结论与任务保护状态不一致', ''
    if record['state'] == 'released':
        if _passed(cache, detail, record, sid, tid, now, _ttl(cfg, rule)):
            return True, '本人考核已确认解除', account
        return False, '缺少本次个人通过记录', ''
    if (tid in cache['rows'] or detail.get('online') or record.get('detail_positive')
            or any(record.get('signals', {}).values())
            or not transferable and rule.get('detection') != 'detail'):
        return False, '缺少完整本人核验或仍有考核证据', ''
    return True, '本人分类已查全，无本次考核，仅允许核对失效退种', account


def assessment(helper, lock, downloader, torrent_hash, added_at, site, tid, tags):
    """只核对失效退种的个人证据。调用方另查 Tracker、详情页和文件，配置免考不能代替个人证据。"""
    if helper._stop.is_set() or not lock.acquire(blocking=False):
        return dict(can_retire=False, reason='助手繁忙或未运行', account_id='')
    try:
        passed, reason, account = _check(helper, downloader, torrent_hash, added_at, site, tid, tags, time.time())
        return dict(can_retire=passed, reason=reason, account_id=account)
    except Exception:
        return dict(can_retire=False, reason='助手不可用或考核记录格式异常', account_id='')
    finally:
        lock.release()
