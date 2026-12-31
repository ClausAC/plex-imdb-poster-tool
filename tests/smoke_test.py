import importlib.util, sys, tempfile, gzip, io, xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch
from PIL import Image, ImageDraw
path=Path(__file__).resolve().parents[1]/"plex_imdb_posters.py"
spec=importlib.util.spec_from_file_location("tool",path)
tool=importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
im=Image.new("RGB",(600,900),"#334d62")
d=ImageDraw.Draw(im)
d.rectangle((60,140,540,780),fill="#648299")
buf=io.BytesIO();im.save(buf,"PNG");original=buf.getvalue()
xml=ET.fromstring('<Video type="movie" ratingKey="101" title="Synthetic demo" year="2024" librarySectionID="1" thumb="/library/metadata/101/thumb/123"><Guid id="imdb://tt1234567"/><Media videoResolution="720"/><Media videoResolution="4k"/></Video>')
assert tool.imdb_id(xml)=="tt1234567"
assert tool.resolution(xml)=="4K"
assert tool.imdb_id(ET.fromstring('<Video guid="com.plexapp.agents.imdb://tt0123456?lang=en"/>'))=="tt0123456"
assert tool.imdb_id(ET.fromstring('<Video><Guid id="imdb://tt1"/><Guid id="imdb://tt2"/></Video>')) is None
class FakePlex:
    def __init__(self, folder):
        self.store=Path(folder); self.current=original; self.uploads=0; self.fail=False
    def poster(self,item): return self.current
    def detail(self,key): return xml
    def upload(self,key,raw):
        self.uploads+=1
        if self.fail: raise tool.ToolError("simulated failure")
        self.current=raw
with tempfile.TemporaryDirectory() as t:
    p=FakePlex(t)
    file=Path(t)/"ratings.gz"
    with gzip.open(file,"wt") as g:g.write("tconst\taverageRating\tnumVotes\ntt1234567\t8.4\t105\ntt2\t7.3\t90\n")
    assert tool.load_ratings(file,{"tt1234567"})=={"tt1234567":"8.4"}
    plan=tool.candidate(p,xml,"8.4")
    assert tool.image_from(plan["output"]).size==(600,900)
    assert p.uploads==0
    assert plan["signature"]==["badge-v1","8.4","4K"]
    tool.apply_one(p,plan); assert p.uploads==1
    _, statefile, backup=tool.state_paths(p,"101")
    assert backup.read_bytes()==original and tool.read_json(statefile)["status"]=="applied"
    assert tool.candidate(p,xml,"8.4") is None
    second=tool.candidate(p,xml,"8.5")
    assert second["original"]==original
    tool.apply_one(p,second); assert p.uploads==2
    assert backup.read_bytes()==original
    old=p.current;p.current=original
    try:tool.candidate(p,xml,"8.6");raise AssertionError("external change accepted")
    except tool.ToolError:pass
    p.current=old
    with patch("builtins.input",return_value="RESTORE"): tool.restore(p)
    assert p.current==original and tool.read_json(statefile)["status"]=="restored"
    third=tool.candidate(p,xml,"8.6")
    p.fail=True
    try:tool.apply_one(p,third);raise AssertionError("failure not raised")
    except tool.ToolError:pass
    assert tool.read_json(statefile)["status"]=="pending"
    p.fail=False
    with patch("builtins.input",side_effect=["RESTORE","RESTORE PENDING"]):tool.restore(p)
    assert p.current==original and tool.read_json(statefile)["status"]=="restored"
    tool.preview_page(p,[plan])
    assert (p.store/"preview"/"index.html").exists()
    print("PASS: rating parsing, GUID matching, resolution, rendering, preview, initial upload, idempotency, update from original, outside edit safety, restoration, pending recovery")
