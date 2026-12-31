"""通过助手公开接口读取保护标签及动作许可。"""
import math
import time


def protection_tags():
    from app.sdk.plugin import PluginManager
    manager = PluginManager()
    method = getattr(manager, 'run_plugin_method', None)
    names = method('HitAndRun', 'protection_tags') if method else None
    if isinstance(names, list) and names and all(isinstance(t, str) and t for t in names):
        return set(names)
    # 旧助手或停止运行时只读取标签名，不推断动作许可。
    config = manager.get_plugin_config('HitAndRun') or {}
    return set(filter(None, [config.get('confirmed_tag') or 'H&R',
                             config.get('pending_tag') or 'H&R待核验',
                             *config.get('tag_aliases', [])]))


FIXED_LABELS = {
    '保留', '勿删', '勿暂停', '误删', '勿转移', '待恢复', '待校验', '待核验',
    'H&R', 'H&R待核验', '转移校验中', '转移待上报', '转移待核对', '转移已暂停',
}


def blocked_tags(tags, extra=()):
    """手工保留与交接标签不允许被清理任务的空标签列表绕过。"""
    return sorted((set(extra) | FIXED_LABELS).intersection(tags)
                  | {tag for tag in tags if tag.startswith('MP转移1/')})


def protection(row, use_hr, extra, *, pause=False, require_exempt=False, require_verified=False, handoff=False):
    """返回拒绝原因，空串只表示通过考核和标签检查。"""
    torrent = row.torrent
    hits = blocked_tags(torrent.tags, extra)
    if hits:
        return '命中保护标签 ' + '、'.join(hits)
    if not torrent.sites_complete or not torrent.site_ids:
        return '站点归属待核验'
    if handoff and (not use_hr or pause or require_exempt or require_verified):
        return '仅允许依据 H&R 助手的交接结论退出重复任务'
    if require_verified and (not use_hr or pause):
        return '需由助手核验本次完成任务的回收许可'
    if require_exempt and not use_hr:
        return '未启用助手，不能确认免考'
    if use_hr:
        try:
            from app.sdk.plugin import PluginManager
            if len(torrent.site_ids) == 1 and row.added_at and row.added_at > 0:
                verdict = PluginManager().run_plugin_method(
                    'HitAndRun', 'assessment', torrent.downloader, torrent.hash,
                    row.added_at, sorted(torrent.site_ids))
                if isinstance(verdict, dict):
                    now = time.time()
                    until = verdict.get('valid_until')
                    if (verdict.get('fresh') is not True or type(until) not in (int, float)
                            or not math.isfinite(until) or until <= now):
                        return '等待本次任务的有效考核结论'
                    if handoff:
                        if verdict.get('state') in ('clear', 'released') and verdict.get('can_transfer') is True:
                            return ''
                        return '尚未取得本次任务的交接许可'
                    if require_exempt and verdict.get('exempt') is not True:
                        return '未确认本下载器和站点的配置免考'
                    if require_verified and (verdict.get('state') not in ('clear', 'released')
                                             or verdict.get('can_transfer') is not True):
                        return '本次任务尚未确认无考核或考核已通过'
                    if pause:
                        if verdict.get('can_pause') is True:
                            return ''
                        return '尚未取得暂停许可'
                    until = verdict.get('reclaim_until')
                    if (verdict.get('can_reclaim') is True and type(until) in (int, float)
                            and math.isfinite(until) and until > now):
                        return ''
                    return '尚未取得回收许可'
        except Exception:
            pass
        return '缺少本次任务的有效考核结论'
    if torrent.hr is not False:
        return 'H&R 未满足或无法确认'
    return ''
