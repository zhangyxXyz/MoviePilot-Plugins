"""Check unmaterialized downloads against the same mapped paths as disk admission."""
from pathlib import PurePosixPath as Path

from app.sdk.services import DownloaderHelper


def _summaries(api, qb):
    if qb:
        rows, error = api.get_torrents()
        if error or rows is None:
            raise ValueError("下载队列不可用")
    else:
        rows = api.trc.get_torrents(arguments=["hashString", "downloadDir", "name", "leftUntilDone"])
    fallback = None
    for row in rows:
        key = row.get("hash" if qb else "hashString")
        roots = {Path(row.get("save_path" if qb else "downloadDir"))}
        if row.get("amount_left" if qb else "leftUntilDone") != 0:
            temp = row.get("download_path") if qb else None
            if not temp and fallback is None:
                prefs = api.qbc.application.preferences if qb else api.trc.get_session()
                use = prefs.get("temp_path_enabled" if qb else "incomplete-dir-enabled")
                fallback = prefs.get("temp_path" if qb else "incomplete-dir") if use else ""
            if temp or fallback:
                roots.add(Path(temp or fallback))
        # qB often reports a single episode here, even if its display name is a season.
        content = row.get("content_path") if qb else None
        if content:
            base = Path(content)
            hints = {base.relative_to(root) for root in roots if base.is_relative_to(root)}
        else:
            hints = set()
        yield key, roots, hints or {Path(row.get("name"))}


def _manifests(api, qb, candidates):
    if qb:
        for key in candidates:
            yield key, api.get_files(key)
    elif candidates:
        # Transmission lists the same top-level name for many individual episodes.
        rows = api.trc.get_torrents(ids=list(candidates), arguments=["hashString", "files"])
        files = {r.get("hashString"): r.get("files") for r in rows}
        for key in candidates:
            yield key, files.get(key)


def _aliases(relative):
    plain = [p.strip(" ") for p in relative.parts]
    if relative.is_absolute() or not plain or any(p in ("", ".", "..") for p in plain):
        return {relative}
    return {relative, Path(*plain)}


def check_queued(downloaders, paths):
    for name in downloaders:
        service = DownloaderHelper().get_service(name=name)
        api = service.instance
        qb = bool(getattr(api, "qbc", None))
        # Compare in this client's namespace without stat'ing every existing task.
        wanted = {Path(remote) / p.relative_to(local)
                  for local, remote in service.config.path_mapping
                  for p in map(Path, paths) if p.is_relative_to(local)}
        if not wanted:
            continue
        prefixes = wanted | {parent for p in wanted for parent in p.parents}
        candidates = {key: roots for key, roots, hints in _summaries(api, qb)
                      if any(root / alias in prefixes for root in roots for hint in hints
                             for alias in _aliases(hint))}
        for key, files in _manifests(api, qb, candidates):
            if not files:
                raise ValueError(f"{name} 同名任务文件清单无法核实")
            for entry in files:
                relative = Path(entry["name"])
                if relative.is_absolute() or ".." in relative.parts:
                    raise ValueError(f"{name} 同名任务文件路径不明确")
                if any(root / alias in wanted for root in candidates[key] for alias in _aliases(relative)):
                    raise ValueError(f"{name} 已有任务占用相同下载路径")
