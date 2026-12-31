"""失效退种仅请求本次个人核验，不解析其他插件的存储。"""

import math
import re

from .hr_labels import blocked_tags, protection_tags


def eligibility(row, site: dict, site_id: int, tid: str, use_hr: bool, now: float) -> tuple[bool, str, str]:
    """账号仅用于当次详情页比对，不写报告。"""
    try:
        from app.sdk.plugin import PluginManager

        t = row.torrent
        if (not t.sites_complete or t.site_ids != {site_id} or site.get('id', site_id) != site_id
                or not re.fullmatch(r'[1-9][0-9]{0,18}', tid)
                or not re.fullmatch(r'[a-f0-9]{40}(?:[a-f0-9]{24})?', t.hash)
                or type(row.added_at) not in (int, float) or not math.isfinite(row.added_at)
                or not 0 < row.added_at <= now):
            return False, '本次任务或站点身份不明确', ''
        # 自有待核验标签仅由助手核对归属，不能解除手动保留、转移中等固定保护。
        hits = set(blocked_tags(t.tags, () if use_hr else protection_tags()))
        if hits and (not use_hr or hits != {'H&R待核验'}):
            return False, '命中手工、交接或考核保护标签', ''
        if not use_hr:
            if t.hr is False:
                return True, '本地保种条件通过', ''
            return False, '本地保种条件未满足或不明确', ''
        manager = PluginManager()
        if not manager.get_plugin_state('HitAndRun'):
            return False, '助手未启用', ''
        # 同进程只传入核对绑定必需的站点信息，不持久化。
        identity = dict(id=site_id, url=site.get('url'), cookie=site.get('cookie'),
                        is_active=site.get('is_active', True))
        result = manager.run_plugin_method('HitAndRun', 'retirement_assessment', t.downloader,
                                           t.hash, row.added_at, identity, tid, sorted(t.tags))
        if isinstance(result, dict):
            if result.get('can_retire') is False:
                return False, result.get('reason') or '未取得个人核验', ''
            if result.get('can_retire') is True and re.fullmatch(r'[1-9][0-9]{0,19}', result.get('account_id', '')):
                return True, result.get('reason') or '本人考核已确认', result['account_id']
    except Exception:
        pass
    return False, '助手不可用或未返回有效的退种核验', ''
