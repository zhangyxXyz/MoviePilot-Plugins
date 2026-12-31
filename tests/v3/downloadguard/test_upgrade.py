import os
import shutil
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import MagicMock
import pytest

from app.plugins import downloadguard as dg
from app.plugins.downloadguard import upgrade as u


@pytest.fixture
def app(monkeypatch):
    p=dg.DownloadGuard()
    p.save_data=MagicMock()
    p.get_data=MagicMock(return_value={})
    p.init_plugin(dict(enabled=True,quality=True,target="qb",downloaders=["qb"],block=True,allow_replace=True))
    p.systemconfig=MagicMock()
    p.systemconfig.get.return_value=[{"download_path":"/","overwrite_mode":"size"}]
    return p


def pair(tmp_path):
    old=tmp_path/"old.mkv"
    old.write_bytes(b"original")
    target=tmp_path/"library.mkv"
    target.hardlink_to(old)
    src=tmp_path/"new.mkv"
    src.write_bytes(b"upgrade")
    return old,src,target


def proposal(tmp_path):
    old,src,target=pair(tmp_path)
    s=dict(relative="new.mkv",size=7,episode=0,old_path=str(old),old_library=str(target),
           stamp=u.stamp(old),old_hash="a"*40)
    task=dict(started=time.time()-3600,title="Movie 2160p",state="等待入库",accepted=True,
              prior=92,score=98,previous={},targets={"0":s},sid=1,roots=[str(tmp_path)],quality=2160,
              media=["themoviedb","22","电影"],season=None)
    d=Obj(fileitem=Obj(path=str(src)),target_path=target,target_storage="local",transfer_type="link",
          mediainfo=Obj(media_source="themoviedb",media_id="22",type="电影"),
          overwrite_mode="size",overwrite=None,cancel=False)
    return task,d


@pytest.mark.parametrize("width,quality",[(3840,2160),(1920,1080)])
def test_real_streams(tmp_path,width,quality):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("requires local ffmpeg and ffprobe")
    p=tmp_path/"clip.mkv"
    subprocess.run(["ffmpeg","-loglevel","error","-f","lavfi","-i",f"color=size={width}x{width//2}:rate=1",
                    "-f","lavfi","-i","anullsrc","-t","1","-c:v","mpeg4","-c:a","aac",str(p)],check=True)
    assert u.probe(p)[0]==quality


@pytest.mark.parametrize("case",["success","fail","downgrade","latest","never","unknown","offline"])
def test_reversible_link(app,tmp_path,monkeypatch,case):
    task,d=proposal(tmp_path)
    key="b"*40
    app.pending[key]=task
    db=MagicMock()
    sub=Obj(type="电影",media_source="themoviedb",media_id="22",current_priority=98,best_version=True,
            episode_priority={},best_version_full=False)
    db.get.return_value=sub
    db.update.side_effect=lambda sid,fields:vars(sub).update(fields)
    monkeypatch.setattr(u,"SubscribeOper",lambda:db)
    monkeypatch.setattr(u,"probe",lambda p:(1080 if Path(p).name.startswith("library") and Path(p).read_bytes()==b"original" else 2160,3600,dict(audio=["eng"],subtitle=["chi"])))
    if case=="downgrade":
        monkeypatch.setattr(u,"probe",lambda p:(2160 if Path(p).name.startswith("library") else 1080,3600,{}))
    if case in ("latest","never"):
        d.overwrite_mode=case
    if case=="unknown":
        d.target_storage="other"
    app.overwrite(Obj(event_data=d))
    if case in ("downgrade","latest","never","unknown"):
        assert d.overwrite is False and d.target_path.read_bytes()==b"original"
        assert sub.current_priority==92 and app.pending[key]['state']=='已回退'
        return
    assert d.overwrite
    app.intercept(Obj(event_data=d))
    assert d.cancel is False
    d.target_path.unlink()
    d.target_path.hardlink_to(d.fileitem.path)
    if case=="offline":
        sub.current_priority=100
    data=dict(download_hash=key,fileitem=d.fileitem)
    app._settle(data,case=="success")
    if case=="success":
        assert not app.pending
        assert d.target_path.read_bytes()==b"upgrade" and sub.current_priority==98
        assert any(c.args[0]=="verified_upgrades" for c in app.save_data.call_args_list)
    else:
        assert app.pending[key]["state"]=="已回退"
        assert d.target_path.read_bytes()==b"original"
        assert sub.current_priority==(100 if case=="offline" else 92)
    assert (tmp_path/"old.mkv").read_bytes()==b"original" and not list(tmp_path.glob("*.bak"))


def test_unrelated_episode_does_not_confirm(app,tmp_path):
    task,d=proposal(tmp_path)
    app.pending["b"*40]=task
    app._settle(dict(download_hash="b"*40,fileitem=Obj(path=str(tmp_path/"foo"))),True)
    assert app.pending and not app.save_data.called
    e=Obj(event_data=Obj(subscribe=Obj(id=1),cancel=False))
    app.hold(e)
    assert e.event_data.cancel


def test_partial_episode_and_newer_score(monkeypatch):
    db=MagicMock()
    sub=Obj(type="电视剧",media_source="themoviedb",media_id="22",current_priority=98,best_version=True,
            episode_priority={"1":98,"2":100},best_version_full=False,start_episode=1,total_episode=2)
    db.get.return_value=sub
    db.update.side_effect=lambda sid,fields:vars(sub).update(fields)
    monkeypatch.setattr(u,"SubscribeOper",lambda:db)
    u.restore_score(dict(sid=3,media=["themoviedb","22","电视剧"],score=98,prior=90,
                         previous={"1":90,"2":93}),["1","2"])
    assert sub.episode_priority=={"1":90,"2":100} and sub.current_priority==90


def test_no_client_acceptance(app,monkeypatch,tmp_path):
    task,d=proposal(tmp_path)
    task["accepted"]=False
    app.pending["b"*40]=task
    import app.db.oper.downloadhistory as db
    monkeypatch.setattr(db.DownloadHistoryOper,"get_by_hash",lambda *a:None)
    monkeypatch.setattr(dg.safety,"lookup",lambda *a:None)
    app.reconcile()
    assert app.pending
    monkeypatch.setattr(dg.safety,"lookup",lambda *a:{})
    app.reconcile()
    assert not app.pending


def test_cross_client_does_not_confirm(app,tmp_path):
    task,_=proposal(tmp_path)
    task.update(accepted=False,downloader="qb",episodes=[1,2])
    key="b"*40
    app.pending[key]=task
    data=dict(hash=key,downloader="flow",source='Subscribe|{"id":1}',episodes=[1,2])
    app.accepted(Obj(event_data=data))
    assert not task["accepted"]
    data.update(downloader="qb",episodes=[1])
    app.accepted(Obj(event_data=data))
    assert not task["accepted"]
    data.update(episodes=[1,2])
    app.accepted(Obj(event_data=data))
    assert task["accepted"]


def test_third_party_link_never_overwritten(tmp_path):
    task,d=proposal(tmp_path)
    item=task["targets"]["0"]
    b=tmp_path/"b"
    b.hardlink_to(d.target_path)
    item.update(backup=str(b),new_stamp=u.stamp(d.fileitem.path))
    d.target_path.unlink()
    d.target_path.write_bytes(b"another version")
    with pytest.raises(ValueError):
        u.undo(task)
    assert d.target_path.read_bytes()==b"another version" and b.read_bytes()==b"original"


def test_rolled_back_pack_blocks_retries_and_siblings_after_reload(app, tmp_path, monkeypatch):
    task, d = proposal(tmp_path)
    task["targets"]["2"] = dict(relative="S01E02.mkv", size=7)
    key = "c" * 40
    app.pending[key] = task
    undo, restore = MagicMock(), MagicMock()
    monkeypatch.setattr(u, "undo", undo)
    monkeypatch.setattr(u, "restore_score", restore)
    d.overwrite_mode = "latest"
    app.overwrite(Obj(event_data=d))
    assert d.overwrite is False and task["state"] == "已回退"
    app.get_data.return_value = app.save_data.call_args.args[1]
    app.init_plugin(dict(enabled=True, quality=True, target="qb", downloaders=["qb"], block=True, allow_replace=True))
    for filename in ("new.mkv", "S01E02.mkv"):
        d.fileitem.path = str(tmp_path / filename)
        d.overwrite, d.cancel, d.overwrite_mode = None, False, "size"
        app.overwrite(Obj(event_data=d))
        assert d.overwrite is False and "同包" in d.reason
        app.intercept(Obj(event_data=d))
        assert d.cancel and "同包" in d.reason
    undo.assert_called_once()
    restore.assert_called_once()
    e = Obj(event_data=Obj(subscribe=Obj(id=1), cancel=False))
    app.hold(e)
    assert not e.event_data.cancel and d.target_path.read_bytes() == b"original"


def test_4k_cover_does_not_qualify_a_1080p_movie(tmp_path, monkeypatch):
    _, src, _ = pair(tmp_path)
    raw = b'{"format":{"duration":"1800"},"streams":[{"codec_type":"video","width":3840,"height":2160,"disposition":{"attached_pic":1}},{"codec_type":"video","width":1920,"height":1080},{"codec_type":"audio"}]}'
    def probe(cmd, **kwargs):
        assert any("stream_disposition=attached_pic" in value for value in cmd)
        return Obj(stdout=raw)
    monkeypatch.setattr(u.subprocess, "run", probe)
    assert u.probe(src)[0] == 1080


@pytest.fixture
def repeated_upgrade(tmp_path,monkeypatch):
    old,current,target=pair(tmp_path)
    target.unlink()
    target.hardlink_to(current)
    def history(src,dest,h,day):
        return Obj(status=True,src=str(src),dest=str(dest),download_hash=h*40,
                   date=f"2026-12-{day:02d} 12:30:00",seasons="S01",episodes="E01")
    rows=[history(old,target,"a",1),history(current,target,"b",2)]
    monkeypatch.setattr(u,"TransferHistoryOper",lambda:Obj(get_by=lambda **kwargs:rows))
    media=Obj(media_source="themoviedb",media_id="22",type="电影")
    return rows,media,current,target


@pytest.mark.parametrize("reverse",[False,True])
def test_repeated_upgrade_uses_unique_current_hardlink(repeated_upgrade,reverse):
    rows,media,current,target=repeated_upgrade
    if reverse:
        rows.reverse()
    actual=u.histories(media,None,[])
    assert actual=={"0":dict(old_path=str(current),old_hash="b"*40,
                             old_library=str(target),stamp=u.stamp(current),episode=0)}
    assert target.read_bytes()==b"upgrade" and (target.parent/"old.mkv").read_bytes()==b"original"


@pytest.mark.parametrize("case",["ambiguous","failed","rollback","equal","undated","other","missing","unrelated"])
def test_repeated_upgrade_never_guesses_current_source(repeated_upgrade,case):
    rows,media,current,target=repeated_upgrade
    previous,latest=rows
    old=Path(previous.src)
    if case=="ambiguous":
        old.unlink()
        old.hardlink_to(current)
    elif case=="failed":
        latest.status=False
    elif case=="rollback":
        target.unlink()
        target.hardlink_to(old)
    elif case=="equal":
        previous.date=latest.date
    elif case=="undated":
        previous.date=None
    elif case=="other":
        other=target.with_name("other.mkv")
        other.hardlink_to(old)
        previous.dest=str(other)
    elif case=="missing":
        old.unlink()
    elif case=="unrelated":
        target.unlink()
        target.write_bytes(current.read_bytes())
    with pytest.raises(ValueError):
        u.histories(media,None,[])


def test_repeated_upgrade_is_scoped_to_one_episode(repeated_upgrade):
    rows,media,current,target=repeated_upgrade
    media.type="电视剧"
    rows.append(Obj(**{**vars(rows[0]),"episodes":"E02"}))
    assert u.histories(media,1,{1})["1"]["old_hash"]=="b"*40
    with pytest.raises(ValueError):
        u.histories(media,1,{1,2})
