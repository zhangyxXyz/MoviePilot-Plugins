"""逐集升级证明。下载获准不会产生可回收的旧版记录。"""
from __future__ import annotations
from collections import defaultdict
from pathlib import Path
import json
import os
import re
import subprocess
import time
import uuid

from app.chain.subscribe import SubscribeChain
from app.db.oper.subscribe import SubscribeOper
from app.db.oper.transferhistory import TransferHistoryOper
from .safety import info_hash

VIDEO = {".mkv", ".mp4", ".ts", ".m2ts", ".avi", ".mov", ".m4v"}
CUT = re.compile(r"(?i)(director.?s.?cut|extended|theatrical|uncut|imax|remastered|unrated|加长版|导演剪辑版|重制版|剧场版)")


def identity(media):
    source = getattr(media, "media_source", None)
    kind = getattr(media, "type", None)
    return (str(getattr(source, "value", source) or ""), str(getattr(media,"media_id", "") or ""),
            str(getattr(kind, "value", kind) or ""))


def version(title):
    return sorted(set(x.lower() for x in CUT.findall(title)))


def resolution(label):
    choices = {2160 if value.lower() in ("4k","uhd","2160p") else int(value[:-1])
               for value in re.findall(r"(?i)(?<![a-z0-9])(2160p|4k|uhd|1080p|720p|480p)(?![a-z0-9])", label)}
    return choices.pop() if len(choices) == 1 else 0


def episode(path):
    found = re.findall(r"(?i)(?:S\d{1,3})?E[P]?(\d{1,4})(?!\d)", Path(path).name)
    return int(found[0]) if len(found)==1 else None


def stamp(path):
    p=Path(path)
    if not p.is_absolute() or p.resolve()!=p or not p.is_file():
        raise ValueError("文件不在可核实的本地路径")
    stat = p.stat()
    if stat.st_size < 1:
        raise ValueError("空文件")
    return [stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns]


def probe(path):
    stamp(path)
    raw = subprocess.run(["ffprobe","-v","error","-show_entries",
                          "format=duration:stream=codec_type,width,height:stream_tags=language:stream_disposition=attached_pic",
                          "-of","json",str(path)], capture_output=True, timeout=15, check=True)
    data = json.loads(raw.stdout)
    streams = data["streams"]
    width,height = max((int(t.get("width",0)), int(t.get("height",0)))
                       for t in streams if t["codec_type"]=="video" and not t.get("disposition",{}).get("attached_pic"))
    quality = 2160 if width >= 3600 or height >= 2000 else 1080 if width >= 1800 or height >= 1000 else 720 if width >= 1200 or height >= 700 else 0
    languages = defaultdict(set)
    for t in streams:
        languages[t["codec_type"]].add(t.get("tags",{}).get("language","und").lower())
    seconds = float(data["format"]["duration"])
    if not (quality and 0 < seconds < 86400 and languages["audio"]):
        raise ValueError("媒体信息不完整")
    return quality,seconds,languages


def compare(old, new, required_audio=(), required_sub=(), allow_same=False):
    q1,t1,lang1 = probe(old)
    q2,t2,lang2 = probe(new)
    if q2 < q1 or abs(t2-t1)>max(60,t1*.04):
        raise ValueError("分辨率下降或片长差异过大")
    if version(Path(old).name) != version(Path(new).name):
        raise ValueError("剪辑版本需人工核对")
    for kind,required in (("audio",required_audio),("subtitle",required_sub)):
        if not set(required).issubset(lang2[kind]):
            raise ValueError("缺少必需音轨或字幕")
    if q2 == q1 and not allow_same:
        raise ValueError("同分辨率需人工确认版本差异")
    return q2


def histories(media, season, episodes):
    source,mid,kind=identity(media)
    if not (source and mid and kind):
        raise ValueError("媒体身份不完整")
    rows=TransferHistoryOper().get_by(media_source=source,media_id=mid,mtype=kind) or []
    grouped=defaultdict(list)
    for row in rows:
        if not row.status or not row.dest or Path(row.dest).suffix.lower() not in VIDEO:
            continue
        ep=0
        if kind=="电视剧":
            if row.seasons != f"S{int(season):02d}":
                continue
            if not re.fullmatch(r"E\d+", row.episodes or ""):
                if Path(row.dest).exists():
                    raise ValueError("旧集对应关系不明")
                continue
            ep=int(row.episodes[1:])
            if episodes and ep not in episodes:
                continue
        if not Path(row.dest).is_file():
            continue
        if not row.src or not info_hash(row.download_hash):
            raise ValueError("缺少旧版下载记录")
        grouped[ep,row.dest].append(row)
    result={}
    for (ep,path), versions in grouped.items():
        if str(ep) in result:
            raise ValueError("库中有多个有效版本，等待核对")
        dest=stamp(path)
        matches=[v for v in versions if stamp(v.src)==dest]
        if len(matches)!=1 or Path(matches[0].src)==Path(path):
            raise ValueError("旧版硬链接或源任务已改变")
        current=matches[0]
        if len(versions)>1:
            # MoviePilot 按源路径保存历史。只忽略同一库入口、早于当前硬链接的成功记录。
            # 历史行可能被原地更新，不能依赖主键或数据库返回顺序。
            def recorded(v):
                try:
                    return time.strptime(str(getattr(v,"date","")), "%Y-%m-%d %H:%M:%S")
                except ValueError:
                    raise ValueError("整理时间不明确，等待核对") from None
            latest=recorded(current)
            if any(recorded(v)>=latest for v in versions if v is not current):
                raise ValueError("旧版替换顺序不明确，等待核对")
            if stamp(path)!=dest or stamp(current.src)!=dest:
                raise ValueError("核对期间库入口或源文件已变化")
        result[str(ep)]=dict(old_path=current.src, old_hash=current.download_hash,
                             old_library=path, stamp=dest, episode=ep)
    return result


def scope(data):
    source = str(data.origin or "")
    if not source.startswith("Subscribe|"):
        return {}
    sid=int(json.loads(source.split("|",1)[1])["id"])
    sub=SubscribeOper().get(sid)
    if not sub:
        raise ValueError("订阅身份无法确认")
    torrent=data.context.torrent_info
    return dict(sid=sid,best=bool(sub.best_version),media=list(identity(sub)), season=sub.season, episodes=sorted(set(data.episodes or [])),
                title=torrent.title, score=int(torrent.pri_order or 0), prior=int(sub.current_priority or 0),
                previous=SubscribeChain.get_episode_priority(sub), enclosure=torrent.enclosure, page_url=torrent.page_url)


def plan(request, selected, roots):
    """Keep only data needed to validate the eventual TransferComplete events."""
    sub=SubscribeOper().get(request["sid"])
    if not sub or not sub.best_version or list(identity(sub)) != request["media"]:
        raise ValueError("订阅身份已变化")
    title=request["title"]
    q=resolution(title)
    if not q:
        raise ValueError("无法确认洗版分辨率")
    is_tv=request["media"][2]=="电视剧"
    targets={}
    for filename,size in selected.items():
        if Path(filename).suffix.lower() not in VIDEO:
            continue
        ep=episode(filename) if is_tv else 0
        if ep is None or str(ep) in targets or (resolution(filename) and resolution(filename)!=q):
            raise ValueError("集数或版本不唯一")
        targets[str(ep)]=dict(relative=filename, size=size)
    if not targets or (is_tv and request["episodes"] and set(map(int,targets))!=set(request["episodes"])):
        raise ValueError("目标选集未确认")
    existing=histories(sub,request["season"],set(map(int,targets)))
    for ep,item in targets.items():
        old=existing.get(ep)
        if not old:
            if (not is_tv and request["prior"] or request["previous"].get(ep)):
                raise ValueError("旧分数已有记录但未找到旧版，请核对")
            continue
        old_q=probe(old["old_library"])[0]
        if q < old_q or version(title)!=version(Path(old["old_path"]).name):
            raise ValueError("禁止降低分辨率或更换剪辑版本")
        prior=int(request["previous"].get(ep,request["prior"]) or 0)
        if q == old_q and request["score"] <= prior:
            raise ValueError("同档保留现版")
        item.update(old)
    return {k:v for k,v in request.items() if k not in ("enclosure","page_url")} | dict(
        roots=[str(p) for p in roots], targets=targets, quality=q, started=time.time(), state="等待入库")


def locate(pending, src):
    candidates = [(key,task,ep,item) for key,task in pending.items()
                  for ep,item in task["targets"].items()
                  if any(Path(base)/item["relative"] == Path(src) for base in task["roots"])]
    if len(candidates)>1:
        raise ValueError("多个升级任务使用同一文件")
    return candidates[0] if candidates else None


def prepare_link(task,item,src,target,audio,subs):
    """Only hardlink replacement is allowed. Leave a reversible old inode until verification."""
    src,target=Path(src),Path(target)
    if not target.is_absolute() or target.resolve()!=target or src==target or stamp(src)[2]!=item["size"]:
        raise ValueError("源文件或目标路径不可验证")
    if item.get("old_library"):
        old=Path(item["old_library"])
        if stamp(old)!=item["stamp"] or stamp(item["old_path"])!=item["stamp"]:
            raise ValueError("旧版身份发生变化")
        if target!=old and target.exists():
            raise ValueError("另一版本已占用目标路径")
        if version(Path(item["old_path"]).name)!=version(src.name):
            raise ValueError("剪辑版本无法确认")
        measured=compare(old,src,audio,subs,allow_same=task["score"]>int(task["previous"].get(str(item["episode"]),task["prior"]) or 0))
        if measured!=task["quality"]:
            raise ValueError("实片与标注分辨率不一致")
        if old==target and not item.get("backup"):
            backup=old.with_name(".mp-guard-"+uuid.uuid4().hex+".bak")
            os.link(old,backup,follow_symlinks=False)
            item["backup"]=str(backup)
        if old==target and stamp(item["backup"])!=item["stamp"]:
            raise ValueError("旧版恢复链接失效")
    elif target.exists():
        raise ValueError("目标文件已存在但无明确替换关系")
    else:
        res,_,streams=probe(src)
        if res!=task["quality"] or not set(audio)<=streams["audio"] or not set(subs)<=streams["subtitle"]:
            raise ValueError("实片分辨率、音轨或字幕不符合要求")
    item.update(new_path=str(src),library_path=str(target),new_stamp=stamp(src))


def finish(task,item):
    if stamp(item["library_path"])!=item["new_stamp"] or stamp(item["new_path"])!=item["new_stamp"]:
        raise ValueError("入库文件并未指向已验证源文件")
    if probe(item["library_path"])[0]!=task["quality"]:
        raise ValueError("入库结果无法核实")
    item["done"]=True
    return all(t.get("done") and stamp(t["library_path"])==t["new_stamp"] for t in task["targets"].values())


def undo(task):
    for item in task["targets"].values():
        if not item.get("backup"):
            continue
        backup=Path(item["backup"])
        target=Path(item["old_library"])
        if backup.exists() and stamp(backup)==item["stamp"]:
            if not os.path.lexists(target):
                os.link(backup,target)
            elif stamp(target)==item["new_stamp"]:
                os.replace(backup,target)
        if stamp(target)!=item["stamp"]:
            raise ValueError("原入口身份已变更，不自动覆盖")
        if backup.exists() and stamp(backup)==item["stamp"]:
            backup.unlink()


def publish(verified,task,key):
    groups=defaultdict(list)
    for ep,t in task["targets"].items():
        if t.get("old_hash") and t["old_hash"]!=key:
            groups[t["old_hash"]].append(dict(old_path=t["old_path"],new_path=t["new_path"],
                library_path=t["library_path"],episode=int(ep),old_library=t["old_library"],old_stamp=t.get("stamp"),new_stamp=t.get("new_stamp")))
    for old,files in groups.items():
        verified.setdefault(old+":"+key, dict(old_hash=old,new_hash=key,files=files,
            media_key="|".join(task["media"]+[str(task["season"]),str(version(task["title"]))]),
            verified_at=time.time()))


def restore_score(task,failed):
    db=SubscribeOper()
    sub=db.get(task["sid"])
    if not sub or list(identity(sub))!=task["media"] or not sub.best_version:
        return
    fields={}
    scores=SubscribeChain.get_episode_priority(sub)
    for ep in failed:
        if scores.get(ep)==task["score"]:
            if ep in task["previous"]:
                scores[ep]=task["previous"][ep]
            else:
                scores.pop(ep,None)
            fields["episode_priority"]=scores
    if fields and not sub.best_version_full:
        fields["current_priority"]=SubscribeChain.get_best_version_current_priority(sub,scores)
    elif sub.current_priority==task["score"] and task["prior"]!=task["score"]:
        fields["current_priority"]=task["prior"]
    if fields:
        db.update(task["sid"],fields)
        latest=db.get(task["sid"])
        if any(getattr(latest,k)!=v for k,v in fields.items()):
            raise ValueError("回退分数待核实")
