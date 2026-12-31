"""按需回收仅为本轮已筛选的候选腾出全局配额，不保存下载链接或种子内容。"""
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Callable


@contextmanager
def try_admission(plugin, task):
    """站点任务已持有自身锁和刷流锁。其他调度可能反向等待，只尝试、不等待。"""
    acquired = []
    try:
        locks = [plugin._global_delete_lock, plugin._config_lock]
        for lock in locks:
            if not lock.acquire(blocking=False):
                yield False
                return
            acquired.append(lock)
        for key in sorted(plugin._task_configs):
            if key == task.id:
                continue
            lock = plugin._task_locks.get(key)
            if lock is None or not lock.acquire(blocking=False):
                yield False
                return
            acquired.append(lock)
        yield plugin._get_task_config(task.id) is task
    finally:
        for lock in reversed(acquired):
            lock.release()


@dataclass
class SpaceRequest:
    reserved: int
    size: int
    limit: int
    validate: Callable[[], bool]
    available: Callable[[], int]
    occupied: int = 0
    reclaimed: int = 0
    status: str = 'not_ready'

    @property
    def shortfall(self):
        return max(0, max(self.occupied, self.reserved) + self.size - self.limit)

    def select(self, ready, occupied, rows, recent=None):
        """估算值与实际清单取较大值。比较单组、几组小文件及按闲置排序方案。"""
        self.occupied = occupied
        if not 0 < self.size <= self.limit or not self.shortfall:
            return []
        if sum(g['bytes'] for g in ready) < self.shortfall:
            return []

        def rank(group):
            return (max(rows[h]['last_activity'] for h in group['hashes']),
                    sum(rows[h]['uploaded'] for h in group['hashes']), group['hashes'])

        def take(pool):
            result, left = [], self.shortfall
            for group in pool:
                result.append(group)
                left -= group['bytes']
                if left <= 0:
                    break
            return result

        pool = sorted(ready, key=rank)
        def loss(group):
            return recent.get(group.get('main', group['hashes'][0]))

        # 不改变可释放空间和组数的优先级。只有可比较的等体积组才互换顺序。
        if recent:
            sizes = {}
            for i, group in enumerate(pool):
                if loss(group) is not None:
                    sizes.setdefault(group['bytes'], []).append(i)
            for indices in sizes.values():
                for i, group in zip(indices, sorted((pool[j] for j in indices), key=loss)):
                    pool[i] = group
        candidates = [take(pool), take(sorted(pool, key=lambda g: g['bytes']))]
        fits = [g for g in pool if g['bytes'] >= self.shortfall]
        if fits:
            candidates.append([min(fits, key=lambda g: g['bytes'])])
        def cost(batch):
            return sum(g['bytes'] for g in batch), len(batch)

        selected = min(candidates, key=cost)
        if recent and all(loss(g) is not None for g in selected):
            ties = [batch for batch in candidates if cost(batch) == cost(selected)
                    and all(loss(g) is not None for g in batch)]
            selected = min(ties, key=lambda batch: sum(map(loss, batch)))
        if self.available() + sum(g['bytes'] for g in selected) < self.size:
            return []
        return selected
