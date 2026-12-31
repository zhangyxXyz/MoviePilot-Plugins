"""辅种来源独立存储。历史关联本身不代表本次任务已通过整种校验。"""
from threading import Lock

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


_LOCK = Lock()
_KEY = "reseed_origins"
_HASH = r"^[a-fA-F0-9]{40}([a-fA-F0-9]{24})?$"


class Origin(BaseModel):
    """补录只接受身份字段。零下载状态由插件用下载器实时数据判断。"""

    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    hash: str = Field(pattern=_HASH)
    source_hash: str = Field(pattern=_HASH)
    downloader: str = Field(min_length=1, max_length=255)
    site_id: int = Field(gt=0)
    torrent_id: str = Field(pattern=r"^[1-9][0-9]{0,18}$")
    added_at: int = Field(gt=0)

    @field_validator("hash", "source_hash")
    @classmethod
    def lowercase(cls, value):
        return value.lower()

    @model_validator(mode="after")
    def check_identity(self):
        if (self.hash == self.source_hash or not self.downloader.isprintable()
                or self.downloader.strip() != self.downloader):
            raise ValueError("辅种身份无效")
        return self

    @property
    def key(self):
        return f"{self.downloader}:{self.hash}"

    def in_history(self, history):
        return isinstance(history, list) and any(
            isinstance(entry, dict) and entry.get("downloader") == self.downloader
            and isinstance(entry.get("torrents"), list)
            and any(isinstance(h, str) and h.lower() == self.hash for h in entry["torrents"])
            for entry in history
        )


def complete_zero(row):
    """零下载必须有累计字节数。拒绝缺失值、选集完成、下载中和校验中的任务。"""
    total, pieces = row.get("total_size"), row.get("pieces_num")
    if "pieces_num" in row or "pieces_have" in row:
        if not (type(pieces) is int and pieces > 0 and type(row.get("pieces_have")) is int
                and row["pieces_have"] == pieces):
            return False
    return (row.get("state") in ("uploading", "stalledUP", "pausedUP", "stoppedUP", "queuedUP", "forcedUP")
            and type(row.get("progress")) in (float, int) and row["progress"] == 1
            and type(row.get("amount_left")) is int and row["amount_left"] == 0
            and type(row.get("downloaded")) is int and row["downloaded"] == 0
            and type(total) is int and total > 0
            and type(row.get("completed")) is int and row["completed"] == total)


class OriginConflict(Exception):
    """不覆盖损坏或相互冲突的辅种身份。"""


def save_origin(plugin, origin: Origin, *, new=False, backfill=False):
    """仅新建回执可替换更早的同哈希任务。队列只能核准原记录，补录只能新增。"""
    record = dict(origin.model_dump(), zero_verified=not new)
    with _LOCK:
        records = plugin.get_data(key=_KEY)
        if records is None:
            records = {}
        if not isinstance(records, dict):
            raise OriginConflict
        if origin.key in records:
            old = records[origin.key]
            if old == record:
                return False
            if not isinstance(old, dict) or backfill:
                raise OriginConflict
            if new:
                if type(old.get("added_at")) is not int or old["added_at"] >= origin.added_at:
                    raise OriginConflict
            elif old != dict(record, zero_verified=False):
                raise OriginConflict
        elif not (new or backfill):
            raise OriginConflict
        if backfill and any(
                isinstance(item, dict) and item.get("site_id") == origin.site_id
                and item.get("torrent_id") == origin.torrent_id and item.get("hash") != origin.hash
                for item in records.values()):
            raise OriginConflict
        plugin.save_data(key=_KEY, value={**records, origin.key: record})
        return True
