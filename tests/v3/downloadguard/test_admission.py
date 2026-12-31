from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import MagicMock
from concurrent.futures import ThreadPoolExecutor

import pytest
from bencode import bencode
from app.plugins import downloadguard as dg
from app.plugins.downloadguard.admission import manifest, conflicts, locations, Claims
from app.plugins.downloadguard.safety import duplicate, lookup, mapped
from app.runtime.extensions.module.dispatcher import ModuleInvocationDispatcher


def content(name=b"Movie.mkv", files=None):
    info={b"name":name,b"piece length":16384,b"pieces":b"a"*20}
    if files is not None:
        info[b"files"]=[{b"length":7,b"path":[v]} for v in files]
    else:
        info[b"length"]=7
    return bencode({b"info":info})


@pytest.fixture
def setup(tmp_path,monkeypatch):
    for d in ("library","temp"):
        (tmp_path/d).mkdir()
    prefs={"torrent_content_layout":"Original","save_path":"/media","temp_path":"/temp",
           "temp_path_enabled":True}
    api=MagicMock()
    api._category=True
    api.qbc.application.preferences=prefs
    api.qbc.torrents_categories.return_value={"动画":{"savePath":""}}
    api.get_torrents.return_value=([],False)
    s=Obj(name="qb",instance=api,config=Obj(path_mapping=[(str(tmp_path/"library"),"/media"),
                                                           (str(tmp_path/"temp"),"/temp")]))
    monkeypatch.setattr(dg.DownloaderHelper,"get_service",lambda *a,**kw:s)
    monkeypatch.setattr(dg.DownloaderHelper,"get_configs",lambda *a,**kw:{"qb":Obj(default=True)})
    monkeypatch.setattr(dg,"_claims",Claims())
    plugin=dg.DownloadGuard()
    plugin.save_data=MagicMock()
    plugin.get_data=MagicMock(return_value={})
    plugin.init_plugin({"enabled":True,"block":True,"target":"qb","downloaders":["qb"]})
    args=dict(content=content(),download_dir=tmp_path/"library"/"动画",cookie=None,
              category="动画",downloader=None,episodes=None,label=None)
    return plugin,s,args


def test_real_module_short_circuit(setup,tmp_path):
    plugin,s,args=setup
    (tmp_path/"temp"/"Movie.mkv.!qB").write_bytes(b"1234567")
    system=MagicMock()
    dispatch=ModuleInvocationDispatcher(module_catalog=system,
        plugin_catalog=Obj(get_plugin_modules=lambda:{("DownloadGuard","下载保护"):plugin.get_module()}),
        plugin_error_handler=MagicMock(),system_error_handler=MagicMock(),rate_limit_handler=MagicMock())
    assert "临时文件" in dispatch.dispatch("download",**args)[-1]
    system.get_running_modules.assert_not_called()
    assert (tmp_path/"temp"/"Movie.mkv.!qB").read_bytes()==b"1234567"
    (tmp_path/"temp"/"Movie.mkv.!qB").unlink()
    assert dispatch.dispatch("download",**args) is None
    system.get_running_modules.assert_called_once()
    assert "正在提交" in dispatch.dispatch("download",**args)[-1]
    system.get_running_modules.assert_called_once()


@pytest.mark.parametrize("suffix",["",".!qB",".part"])
@pytest.mark.parametrize("size",[7,10])
def test_preserve_existing(setup,suffix,size):
    p,s,args=setup
    args["download_dir"].mkdir()
    f=args["download_dir"]/("Movie.mkv"+suffix)
    f.write_bytes(bytes(size))
    assert p.download(**args)[1] is None
    assert f.stat().st_size==size
    assert p.download(**args)[1] is None
    assert p.save_data.call_count==1


def test_offline_preview_and_disabled(setup):
    p,s,args=setup
    s.instance.get_torrents.return_value=([],True)
    assert "无法核实" in p.download(**args)[-1]
    p.block=False
    assert p.download(**args) is None
    p.stop_service()
    assert p.download(**args) is None and p.get_module()=={}


def test_disabled_outside_target(setup):
    p,s,args=setup
    args.update(downloader="elsewhere",content=b"bad")
    assert p.download(**args) is None


def test_lease_storm(setup):
    p,_,args=setup
    with ThreadPoolExecutor(max_workers=6) as pool:
        results=list(pool.map(lambda i:p.download(**args),range(20)))
    assert results.count(None)==1


@pytest.mark.parametrize("name",[b"../out",b"/abs",b".",b"..",b"m\\bad",b"bad\x00name"])
def test_disallow_untrusted_name(name):
    with pytest.raises(ValueError):
        manifest(content(name),None)


def test_links_and_broken_mounts(tmp_path):
    f=tmp_path/"dir"
    f.symlink_to(tmp_path.parent)
    with pytest.raises(ValueError):
        conflicts([tmp_path],["dir/name"])
    with pytest.raises(ValueError):
        mapped("/media/movie",[(str(tmp_path/"missing"),"/media")])


def test_choose_episodes(monkeypatch):
    from app.plugins.downloadguard import admission
    monkeypatch.setattr(admission,"MetaInfo",lambda x: Obj(episode_list=[int(x[-5])]))
    key,paths,chosen=manifest(content(b"S01",[b"E01.mkv",b"E02.mkv"]),{2})
    assert len(key)==40 and len(paths)==2 and chosen=={"S01/E02.mkv":7}
    with pytest.raises(ValueError):
        manifest(content(b"S01",[b"E01.mkv"]),{2})
    f={"name":"S01/E01.mkv","size":7,"selected":True,"complete":True}
    get=lambda n,k:dict(tags=[],progress=1,state="seeding",files=[f])
    assert "选集不同" in duplicate(["TR"],key,chosen.items(),"TR",get)
    assert "归档" in duplicate(["TR"],key,[("S01/E01.mkv",7)],"TR",get)


def test_delayed_download_inventory_and_category(setup,tmp_path):
    _,s,args=setup
    assert tmp_path/"library"/"动画" in locations(s,args["download_dir"],"动画")
    with pytest.raises(ValueError):
        locations(s,args["download_dir"],"未知")
    s.instance.qbc.application.preferences["torrent_content_layout"]="Subfolder"
    with pytest.raises(ValueError):
        locations(s,args["download_dir"],"动画")
    assert lookup("qb","a"*40)=={}
    assert lookup("qb","a"*10) is None


def test_form_page(setup):
    p,_,_=setup
    assert p.get_page()[0]["component"]=="VList"
    assert not p.get_form()[1]["block"]


@pytest.mark.parametrize("via_temp",[False,True])
def test_queued_occupancy_outlives_claims(setup,via_temp):
    p,s,args=setup
    api=s.instance
    save="/media/elsewhere" if via_temp else "/media/动画"
    row=dict(hash="a"*40,save_path=save,download_path="/temp/动画",amount_left=7,
             content_path=save+"/Movie.mkv",name="renamed",state="pausedDL")
    api.get_torrents.side_effect=lambda ids=None: ([],False) if ids else ([row],False)
    api.get_files.return_value=[{"name":"Movie.mkv","priority":0}]
    dg._claims.reserve(row["hash"],{str(args["download_dir"]/"Movie.mkv")},now=-181)
    assert "占用相同下载路径" in p.download(**args)[-1]
    api.get_files.assert_called_once_with("a"*40)
    api.get_torrents.side_effect=None
    assert p.download(**args) is None


@pytest.mark.parametrize("file,blocked",[("E01.mkv",True),("E02.mkv",False),(None,True)])
def test_only_overlapping_packages_need_a_manifest(setup,file,blocked):
    p,s,args=setup
    args["content"]=content(b"Show",[b"E01.mkv"])
    api=s.instance
    rows=[dict(hash=f"{i:040x}",save_path="/media/动画",amount_left=0,
               content_path=f"/media/动画/Show/E{i+10}.mkv",name="Show") for i in range(900)]
    rows.append(dict(hash="a"*40,save_path="/media/动画",amount_left=0,
                     content_path="/media/动画/Show",name="Show"))
    api.get_torrents.side_effect=lambda ids=None: ([],False) if ids else (rows,False)
    api.get_files.return_value=[{"name":"Show/"+file}] if file else None
    result=p.download(**args)
    assert (result is not None)==blocked
    if blocked:
        assert "路径" in result[-1] or "文件清单" in result[-1]
    api.get_files.assert_called_once_with("a"*40)


def test_shared_transmission_temp_path_batch(setup,monkeypatch,tmp_path):
    p,s,args=setup
    args["content"]=content(b"Show",[b"E01.mkv"])
    tr=Obj(name="tr",instance=MagicMock(qbc=None),config=Obj(
        path_mapping=[(str(tmp_path/"temp"),"/tr/incomplete")]))
    monkeypatch.setattr(dg.DownloaderHelper,"get_service",lambda _,name: tr if name=="tr" else s)
    p.checks=["qb","tr"]
    tr.instance.get_torrents.return_value=([],False)
    rpc=tr.instance.trc
    # Real transmission_rpc containers expose get(), not __getitem__.
    def row(**data):
        return Obj(get=data.get)
    rpc.get_session.return_value=row(**{"incomplete-dir-enabled":True,"incomplete-dir":"/tr/incomplete"})
    candidates=["a"*40,"b"*40]
    def summary(ids=None,arguments=None):
        if ids is None:
            assert "files" not in arguments
            return [row(hashString=h,name="Show",downloadDir="/tr/elsewhere",leftUntilDone=7)
                    for h in candidates]
        assert sorted(ids)==candidates
        return [row(hashString=h,files=[{"name":f"Show/E0{i}.mkv"}]) for i,h in enumerate(ids)]
    rpc.get_torrents.side_effect=summary
    assert "tr 已有任务占用" in p.download(**args)[-1]
    assert rpc.get_torrents.call_count==2
    rpc.get_session.assert_called_once()
    tr.instance.get_files.assert_not_called()


def test_ascii_spaces_preserve_raw_hash_paths_and_selection(tmp_path):
    import hashlib
    from bencode import bdecode
    data = content(b" Title ", [b" Film.mkv", b"subtitle.srt"])
    key, files, selected = manifest(data, None)
    assert key == hashlib.sha1(bencode(bdecode(data, decode=0)[b"info"])).hexdigest()
    assert files == selected == {" Title / Film.mkv": 7, " Title /subtitle.srt": 7}
    checked = conflicts([tmp_path], files)
    assert str(tmp_path / "Title/Film.mkv") in checked
    assert str(tmp_path / " Title / Film.mkv") in checked
    assert str(tmp_path / " Title /Film.mkv") in checked


@pytest.mark.parametrize("root", ["Title ", "Title"])
@pytest.mark.parametrize("suffix", ["", ".part", ".!qB"])
def test_space_variants_block_existing_in_save_and_temp(setup, tmp_path, root, suffix):
    p, s, args = setup
    args["content"] = content(b"Title ", [b"Film.mkv"])
    for d in (tmp_path / "temp", args["download_dir"]):
        f = d / root / ("Film.mkv" + suffix)
        f.parent.mkdir(parents=True)
        f.write_bytes(b"keep")
        assert "已有文件" in p.download(**args)[-1]
        assert f.read_bytes() == b"keep"
        f.unlink()


@pytest.mark.parametrize("root", [b" ", b" .", b" .. ", b". ", b"  \tA", b"A\n", b"A\0B",
                                   b"bad/name", b"bad\\name", b"a"*246, b"\xff", "A　".encode()])
def test_spaces_do_not_hide_unsafe_segments(root):
    with pytest.raises(ValueError):
        manifest(content(root, [b"Movie.mkv"]), None)


def test_extension_and_alias_collisions_blocked():
    with pytest.raises(ValueError, match="扩展名"):
        manifest(content(b"title", [b"movie.mkv "]), None)
    with pytest.raises(ValueError, match="重名"):
        manifest(content(b"title", [b"movie.mkv", b" movie.mkv"]), None)


def test_conflict_alias_across_submissions(setup):
    p, s, args = setup
    args["content"] = content(b"Title ", [b"Film.mkv"])
    assert p.download(**args) is None
    args["content"] = content(b"Title", [b"Film.mkv"])
    assert "正在提交" in p.download(**args)[-1]


@pytest.mark.parametrize("root,held", [("Title ", "Title"), ("Title", "Title ")])
def test_space_variants_detected_before_file_exists(setup, root, held):
    p, s, args = setup
    args["content"] = content(root.encode(), [b"Film.mkv"])
    rows = [dict(hash="a"*40,save_path="/media/动画",name=held,amount_left=0)]
    s.instance.get_torrents.side_effect = lambda ids=None: ([],False) if ids else (rows,False)
    s.instance.get_files.return_value = [{"name":held+"/Film.mkv", "priority":1}]
    assert "占用相同下载路径" in p.download(**args)[-1]


def test_warning_includes_title_and_reason_but_no_site_credentials(setup):
    p, _, args = setup
    p.post_message = MagicMock()
    p.cfg["notify"] = True
    args["content"] = content(b" . ", [b"movie.mkv"])
    for _ in range(2):
        p.capture(Obj(event_data=Obj(origin="Manual", cancel=False,
                      context=Obj(torrent_info=Obj(title="Movie https://example.invalid/t?passkey=hidden")))))
        assert "上级目录" in p.download(**args)[-1]
    p.post_message.assert_called_once()
    text = p.post_message.call_args.kwargs["text"]
    assert "Movie" in text and "上级目录" in text and "hidden" not in text
