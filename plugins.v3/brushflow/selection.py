"""仅改变候选尝试顺序，保留免费、考核、去重和容量检查。"""


def _positive(value):
    # 站点没有提供人数时 SDK 也可能返回 0。
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) <= 10:
        value = int(value)
    return value if type(value) is int and 0 < value <= 2**31 - 1 else None


def counts(item):
    return _positive(getattr(item, 'peers', None)), _positive(getattr(item, 'seeders', None))


def coverage(items):
    pairs = [counts(item) for item in items]
    return dict(total=len(pairs), peers_positive=sum(p is not None for p, _ in pairs),
                seeders_positive=sum(s is not None for _, s in pairs), usable=sum(all(pair) for pair in pairs))


def ordered(items, enabled, added):
    """输入已按发布时间倒排。每五次新增留一次时间优先，过滤失败不消耗名额。"""
    if not enabled:
        yield from items
        return

    def score(index):
        peers, seeds = counts(items[index])
        return peers / (seeds + 1) if peers and seeds else 0

    latest = iter(range(len(items)))
    popular = iter(sorted(range(len(items)), key=score, reverse=True))
    tried = set()
    while len(tried) < len(items):
        source = latest if added() % 5 == 4 else popular
        index = next(i for i in source if i not in tried)
        tried.add(index)
        yield items[index]
