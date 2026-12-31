"""巡检只保存可识别的诊断，原始任务错误和 Tracker 回执仅在内存中匹配。"""

import re


# 分类仅供展示，不能作为退种、清理、交接或 H&R 的依据。
_TRACKER = (
    (r'cannot seed the same torrent|already seeding|重复做种|重复上报',
     '重复做种', '站点提示同一种子重复做种。请核对其他客户端及站点尚未过期的连接'),
    (r'inactive for over \d+ days?.*re-?download',
     '长期未活动', '站点提示任务长期未活动，要求重新下载种子。请核对站内种子记录'),
    (r'\bunregistered torrent\b|torrent (?:is )?not registered|种子未注册',
     '种子未注册', 'Tracker 提示种子未注册，站内详情仍需单独核验'),
    (r'timed? out|timeout|超时', '上报超时', '等待 Tracker 响应超时，请查看下一次上报'),
    (r'http response 0\b', '无响应', '未收到 Tracker 的 HTTP 响应（客户端代码 0），具体网络原因未知'),
    (r'did not respond|no response|无响应', '无响应', '没有收到 Tracker 响应，具体网络原因未知'),
    (r'could not resolve|name or service not known|host not found|域名解析失败',
     '解析失败', '下载器无法解析 Tracker 域名，请检查 DNS'),
    (r'connection refused|connection reset|could not connect|failed to connect',
     '连接失败', '下载器与 Tracker 的连接失败或中断'),
    (r'invalid passkey|passkey (?:is )?invalid|unauthorized|认证失败',
     '认证失败', '站点未通过认证，请核对种子对应的站点账号'),
)
_LOCAL = (
    (r'no space left|disk full|空间不足', '磁盘已满', '下载器报告存储空间不足，请检查磁盘及配额'),
    (r'permission denied|read-only file system|权限不足', '目录权限', '下载器无法访问文件，请检查目录权限和只读挂载'),
    (r'no data found|no such file|file not found|找不到文件', '文件缺失', '下载器找不到数据，请核对路径及挂载'),
)


def _match(rules, message):
    # 不转发原文片段，避免 URL、密钥、IP、文件路径出现在历史记录和通知。
    text = ' '.join(str(message or '')[:2000].lower().split())
    for pattern, label, reason in rules:
        if re.search(pattern, text):
            return label, reason
    if rules is _TRACKER:
        status = re.search(r'\bhttp(?: response)? ([45][0-9]{2})\b', text)
        if status:
            return 'HTTP 错误', f'Tracker 返回 HTTP {status[1]}，请核对站点状态及访问权限'
    return None


def diagnostics(row):
    """区分客户端的任务级错误与各 Tracker 最近一次上报。成功标志也可随附站点警告。"""
    reports = {}
    for stats in row.trackers.values():
        for stat in stats:
            if stat.get('timed_out'):
                reports['上报超时'] = '等待 Tracker 响应超时，请查看下一次上报'
            match = _match(_TRACKER, stat.get('message'))
            if match:
                reports[match[0]] = match[1]
    info = {'announce_issues': sorted(reports)} if reports else {}
    if row.client_state == 'missingFiles':
        source, issue = 'qBittorrent', ('文件缺失', '下载器报告缺少文件，请核对下载目录及挂载')
    elif row.client_state == 'error':
        source, issue = 'qBittorrent', ('任务错误', '下载器返回 error，未提供文件故障原因，请查看客户端执行日志')
    elif row.has_error:
        code = row.tr_error if type(row.tr_error) is int else None
        source = {1: 'Tracker 警告（1）', 2: 'Tracker 错误（2）', 3: '本地错误（3）'}.get(code, '任务错误')
        if code in (1, 2):
            issue = _match(_TRACKER, row.tr_error_text)
            if not issue and not row.tr_error_text.strip() and len(reports) == 1:
                label, text = next(iter(reports.items()))
                issue = label, f'任务未附详情。最近回执提示 {text}'
            if not issue:
                issue = '站点提示', '具体原因未识别，请在下载器中查看 Tracker 提示'
        elif code == 3:
            issue = _match(_LOCAL, row.tr_error_text) or ('本地错误', '下载器报告本地故障，请检查数据目录和磁盘')
        else:
            issue = '任务错误', '未识别的错误类型，请检查下载器任务详情'
    else:
        return info
    info['issue'] = {'source': source, 'category': issue[0], 'reason': issue[1],
                     'tracker': row.tr_error in (1, 2)}
    return info
