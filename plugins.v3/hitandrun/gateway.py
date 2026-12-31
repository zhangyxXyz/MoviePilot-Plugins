"""独立读取下载器与站点身份，只允许标签写入。"""

import re
import hashlib
from urllib.parse import parse_qs, urlsplit
from app.sdk.config import settings
from app.sdk.network import RequestUtils
from app.sdk.services import DownloaderHelper
from . import online, zero_reseed
from .policy import IMMUTABLE, finite, tags


class Gateway:
    def __init__(self, rules):
        self.helper = DownloaderHelper()
        self.policies = {p.site_id: p for p in rules}
        self.sites = {s["id"]: s for s in self.read_sites()}

    @staticmethod
    def read_sites() -> list[dict]:
        """通过宿主认证 API 分页读取站点，避免依赖内部数据库模型。"""
        result = []
        for page in range(1, 101):
            response = RequestUtils(headers={"X-API-KEY": settings.API_TOKEN}, timeout=15).get_res(
                f"http://127.0.0.1:{settings.PORT}{settings.API_V1_STR}/site/",
                params={"page": page, "count": 100},
                allow_redirects=False,
            )
            if response is None or response.status_code != 200:
                raise RuntimeError("无法通过宿主接口读取站点配置")
            payload = response.json()
            rows = payload.get("data") if isinstance(payload, dict) else payload
            if not isinstance(rows, list):
                raise RuntimeError("站点接口返回了未知格式")
            result.extend(rows)
            if len(rows) < 100:
                return result
        raise RuntimeError("站点分页超限，无法确认完整站点范围")

    def service(self, name: str):
        """下载器不可用或类型未知时明确失败。"""
        service = self.helper.get_service(name)
        if not service or not service.instance or service.instance.is_inactive():
            raise RuntimeError(f"下载器 {name} 当前不可用")
        if service.type not in {"qbittorrent", "transmission"}:
            raise RuntimeError("仅支持 qBittorrent 和 Transmission")
        return service

    def resolve_site(self, host: str) -> int | None:
        """精确 Tracker 映射优先，其次使用已配置站点域名的子域匹配。"""
        explicit = [
            p.site_id for p in self.policies.values() if p.site_id in self.sites and host in p.tracker_hosts
        ]
        if len(explicit) > 1:
            return None
        matches = []
        for site in self.sites.values():
            domain = urlsplit(site.get("url") or "").hostname or ""
            domain = domain.removeprefix("www.")
            if domain and (host == domain or host.endswith("." + domain)):
                matches.append(site["id"])
        ids = set(matches + explicit)
        return ids.pop() if len(ids) == 1 else None

    def _comment_id(self, rule, comment):
        """种子备注是外部输入，只保留受信站点详情链接的数字 ID。"""
        if (not rule or not isinstance(comment, str)
                or (rule.detection != "detail" and not getattr(rule, "zero_reseed", False)
                    and not getattr(rule, "stall_reclaim_mib", 0))):
            return None
        site = self.sites.get(rule.site_id) or {}
        if not site.get("is_active", True) or not online.trusted_host(site.get("url"), rule.adapter):
            return None
        if len(comment) > 4096:
            return None
        found = set()
        # 部分发布组在第一行标注组名。只解析独占一行的详情链接，拒绝多站或冲突 ID。
        for line in comment.splitlines():
            line = line.strip()
            if "://" not in line and "details.php" not in line:
                continue
            if (line.count("://") != 1 or re.search(r"[\x00-\x20\x7f]", line)
                    or not online.trusted_host(line, rule.adapter)):
                return None
            target = urlsplit(line)
            ids = parse_qs(target.query, keep_blank_values=True).get("id", [])
            if target.path != "/details.php" or len(ids) != 1:
                return None
            tid = online.detail_id(line, rule.adapter)
            if not tid:
                return None
            found.add(tid)
        return found.pop() if len(found) == 1 else None

    @staticmethod
    def _ambiguous_detail(rule, comment, tid):
        """辅种可能保留原站备注。单一可信外站链接不作为目标站编号，也不构成冲突。"""
        if tid or not isinstance(comment, str) or "details.php" not in comment:
            return False
        if (not rule or len(comment) > 4096 or comment.count("details.php") != 1
                or comment.count("://") != 1):
            return True
        for line in comment.splitlines():
            url = line.strip()
            if "details.php" in url:
                return not any(adapter != rule.adapter and online.trusted_host(url, adapter)
                               and online.detail_id(url, adapter) for adapter in online.HOSTS)
        return True

    def detail_id(self, name, torrent_hash, rule):
        """仅对选定的单个 qB 任务按需补读备注，绝不访问其中的 URL。"""
        if (not rule or rule.detection != "detail" or self.policies.get(rule.site_id) != rule
                or not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", torrent_hash or "")):
            return None
        service = self.service(name)
        if service.type != "qbittorrent":
            return None
        rows = self.snapshot(name, torrent_hash)
        if len(rows) != 1:
            return None
        row = rows[0]
        if (row["hash"] != torrent_hash or not row["sites_complete"]
                or row["site_ids"] != [rule.site_id]):
            return None
        if row["detail_id"]:
            return row["detail_id"]
        properties = service.instance.qbc.torrents_properties(torrent_hash=torrent_hash)
        return self._comment_id(rule, (properties or {}).get("comment"))

    def hr_tags(self, downloader, torrent_hash, add=frozenset(), remove=frozenset(),
                added_at=None, expected_tags=None, zero_completed_at=None):
        """写前核对下载身份与标签快照，写后确认其他标签仍在。"""
        add = {add} if isinstance(add, str) else set(add)
        remove = {remove} if isinstance(remove, str) else set(remove)
        if remove & IMMUTABLE:
            raise RuntimeError("不可移除保留或来源标签")
        if add & remove or any(not isinstance(label, str) or tags(label) != [label]
                               or any(c in label for c in ",，\n\r") for label in add | remove):
            raise RuntimeError("标签名称无效或操作冲突")
        if not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", torrent_hash or "") or not finite(added_at):
            raise RuntimeError("下载身份已变化或未知，不写标签")
        service = self.service(downloader)
        client = service.instance.qbc if service.type == "qbittorrent" else service.instance.trc

        def read():
            rows = (
                client.torrents_info(torrent_hashes=torrent_hash)
                if service.type == "qbittorrent"
                else client.get_torrents(
                    ids=[torrent_hash], arguments=["hashString", "labels", "addedDate"]
                )
            )
            if len(rows) != 1:
                raise RuntimeError("种子尚未出现或已被移除")
            item = rows[0]
            h = str(item.get("hash" if service.type == "qbittorrent" else "hashString") or "").lower()
            if (
                not added_at
                or h != torrent_hash
                or finite(item.get("added_on" if service.type == "qbittorrent" else "addedDate"))
                != added_at
            ):
                raise RuntimeError("下载身份已变化或未知，不写标签")
            if zero_completed_at is not None and (service.type != "qbittorrent"
                    or not zero_reseed.complete(item) or item["completion_on"] != zero_completed_at):
                raise RuntimeError("零下载辅种状态已变化")
            values = item.get("tags" if service.type == "qbittorrent" else "labels")
            if service.type == "qbittorrent" and isinstance(values, str):
                return {v.strip() for v in values.split(",") if v.strip()}
            if not isinstance(values, (list, tuple)) or not all(isinstance(v, str) for v in values):
                raise RuntimeError("无法核实当前标签")
            return set(values)

        current = read()
        if expected_tags is not None:
            expected = set(tags(expected_tags)) if isinstance(expected_tags, str) else set(expected_tags)
            if current != expected:
                raise RuntimeError("标签已变化，请重新核对")
        if current & add:
            raise RuntimeError("标签已由其他操作添加，不能认领")
        if not remove.issubset(current):
            raise RuntimeError("待移除标签已变化，停止操作")
        if not add and not remove:
            return
        desired = (current | add) - remove
        if service.type == "qbittorrent":
            if add:
                client.torrents_add_tags(torrent_hashes=torrent_hash, tags=",".join(sorted(add)))
            if remove:
                if add and read() != current | add:
                    raise RuntimeError("新增标签未确认，保留原标签")
                client.torrents_remove_tags(torrent_hashes=torrent_hash, tags=",".join(sorted(remove)))
        else:
            client.change_torrent(ids=[torrent_hash], labels=sorted(desired))
        actual = read()
        if not desired.issubset(actual) or remove & actual:
            raise RuntimeError("标签更新未确认")

    def snapshot(self, name, torrent_hash=None):
        service = self.service(name)
        qb = service.type == "qbittorrent"
        client = service.instance.qbc if qb else service.instance.trc
        if client is None:
            raise RuntimeError(f"下载器 {name} 尚未建立连接")
        select = (
            ({"torrent_hashes": torrent_hash} if qb else {"ids": [torrent_hash]}) if torrent_hash else {}
        )
        rows = (
            client.torrents_info(**select)
            if qb
            else client.get_torrents(
                **select,
                arguments=[
                    "hashString",
                    "name",
                    "comment",
                    "labels",
                    "percentDone",
                    "leftUntilDone",
                    "secondsSeeding",
                    "uploadRatio",
                    "uploadedEver",
                    "totalSize",
                    "addedDate",
                    "trackerStats",
                    "doneDate",
                ],
            )
        )
        if rows is None:
            raise RuntimeError(f"下载器 {name} 未返回任务列表")
        result = []
        for item in rows:
            h = str(item.get("hash" if qb else "hashString") or "").lower()
            if not h:
                raise RuntimeError("下载器返回缺少 Hash 的任务")
            trackers = client.torrents_trackers(torrent_hash=h) if qb else item.get("trackerStats", [])
            identities = []
            ids, complete = set(), bool(trackers)
            for tracker in trackers:
                if qb and tracker.get("tier") == -1:
                    continue
                try:
                    url = tracker.get("url" if qb else "announce", "")
                    host = (urlsplit(url).hostname or "").lower()
                    if torrent_hash:
                        identities.append(url)
                    sid = self.resolve_site(host) if host else None
                except (TypeError, ValueError):
                    sid = None
                if sid is None:
                    complete = False
                else:
                    ids.add(sid)
            done = item.get("completion_on" if qb else "doneDate")
            rule = self.policies.get(next(iter(ids))) if complete and len(ids) == 1 else None
            comment = item.get("comment")
            comment_checked = True
            if (qb and getattr(rule, "stall_reclaim_mib", 0) and not comment
                    and item.get("state") in ("pausedDL", "stoppedDL")
                    and {"刷流", "刷流异常"} <= set(tags(item.get("tags")))):
                # 部分 qB 版本仅在单任务属性中提供备注，详情编号冲突时不得发放停滞许可。
                try:
                    comment = client.torrents_properties(torrent_hash=h).get("comment")
                except Exception:
                    comment_checked = False
            tid = self._comment_id(rule, comment)
            result.append(
                dict(
                    hash=h,
                    announce_identity=hashlib.sha256(repr(sorted(identities)).encode()).hexdigest()
                    if identities and complete else None,
                    detail_id=tid,
                    completed_at=finite(done) or None,
                    never_completed=done in (0, -1),
                    name=str(item.get("name") or h),
                    site_ids=sorted(ids),
                    sites_complete=complete and bool(ids),
                    tags=tags(item.get("tags" if qb else "labels")),
                    completed=finite(item.get("progress" if qb else "percentDone")) == 1
                    and finite(item.get("amount_left" if qb else "leftUntilDone")) == 0,
                    seed_seconds=finite(item.get("seeding_time" if qb else "secondsSeeding")),
                    ratio=finite(item.get("ratio" if qb else "uploadRatio")),
                    downloaded=finite(item.get("downloaded")) if qb else None,
                    # 仅供重试耗尽的刷流任务与本次扫描交叉核对。保留原始字节数。
                    stall_bytes=(item.get("downloaded"), item.get("completed"), item.get("total_size"))
                    if (qb and comment_checked and item.get("state") in ("stoppedDL", "pausedDL")
                        and item.get("uploaded") == item.get("seeding_time") == 0
                        and (tid or not isinstance(comment, str) or "details.php" not in comment)) else None,
                    zero_complete=qb and zero_reseed.complete(item)
                    and not self._ambiguous_detail(rule, comment, tid),
                    uploaded=finite(item.get("uploaded" if qb else "uploadedEver")),
                    total_size=finite(item.get("total_size" if qb else "totalSize")),
                    added_at=finite(item.get("added_on" if qb else "addedDate")),
                )
            )
        return result
