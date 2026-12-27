"""Bot API 10.4+ exact response shapes with entirely original offline media."""
import copy
import contextlib
import gzip
import hashlib
import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from gift_importer.bot_api import BotGiftClient, HTTPSBotTransport, ImportFailure, NativeAsset, PROVENANCE, _url_ok, file_path, save_recording
from gift_importer.bot_api_cli import main
from gift_importer.fixtures import animation
from gift_importer.media import MAX_BYTES

# Explicitly invalid/fake fixture token. Never used on the network.
TOKEN = "123456:synthetic_fixture_NOT_A_REAL_TELEGRAM_TOKEN"
UNIQUE = "OriginalDemoGift-42"
GIFT_ID = "999990000000000001"
SECRET = "SENTINEL_PRIVATE_42"
ROOT = "https://api.telegram.org"

def envelope(result): return json.dumps({"ok": True, "result":result}).encode()
def sample_sticker(file_id, data, kind="regular"):
    return {"file_id":file_id,"file_unique_id":"unique_"+file_id,"type":kind,
            "width":512,"height":512,"is_animated":True,"is_video":False,
            "file_size":len(data),"custom_emoji_id":"CUSTOM_EMOJI_SHOULD_NOT_EXPORT"}

class FakeBot:
    def __init__(self):
        self.calls=[]
        self.tgs={"regular_fixture":animation(), "model_fixture":animation(True), "symbol_fixture":animation()}
        self.gift={"id":GIFT_ID,"sticker":sample_sticker("regular_fixture",self.tgs["regular_fixture"]),"star_count":15,
                   "publisher_chat":{"id":8888,"title":SECRET}}
        self.unique={"gift_id":GIFT_ID,"base_name":"Original gift demo","name":UNIQUE,"number":42,
          "model":{"name":"Fixture Model","sticker":sample_sticker("model_fixture",self.tgs["model_fixture"],"custom_emoji"),"rarity_per_mille":30},
          "symbol":{"name":"Fixture Symbol","sticker":sample_sticker("symbol_fixture",self.tgs["symbol_fixture"],"custom_emoji"),"rarity_per_mille":4},
          "backdrop":{"name":"Fixture Blue","colors":{"center_color":0x123456,"edge_color":0x333333,"symbol_color":0xABCDEF,"text_color":0xFFFFFF},"rarity_per_mille":20},
          "publisher_chat":{"id":7777,"title":SECRET},"owner":{"name":SECRET},"owned_gift_id":SECRET}
        self.file_info_mutator=lambda obj:obj
        self.api_override=None
        self.file_override=None
    def request(self, method,url,body,limit):
        # Tests only: assert official host and exact allowed path; never print URL.
        if method=="POST":
            assert url.startswith(ROOT+"/bot"+TOKEN+"/")
            route=url.rsplit("/",1)[1]
            args=json.loads(body); self.calls.append((route,args))
            if self.api_override is not None:
                return self.api_override
            if route=="getAvailableGifts":
                assert args=={}
                return envelope({"gifts":[self.gift,{"id":"other","ignored":SECRET}]})
            if route=="getUniqueGift":
                assert args=={"name":UNIQUE}
                return envelope(self.unique)
            if route=="getFile":
                fid=args["file_id"]
                return envelope(self.file_info_mutator({
                    "file_id":fid,"file_unique_id":"unique_"+fid,
                    "file_size":len(self.tgs[fid]),"file_path":"stickers/"+fid+".tgs"}))
            raise AssertionError("unexpected method")
        if method=="GET":
            assert url.startswith(ROOT+"/file/bot"+TOKEN+"/stickers/") and body is None and limit==MAX_BYTES
            fid=url.rsplit("/",1)[1].removesuffix(".tgs")
            self.calls.append(("download",fid))
            return self.tgs[fid] if self.file_override is None else self.file_override
        raise AssertionError("unexpected HTTP method")

class BotTests(unittest.TestCase):
    def setUp(self):
        self.f=FakeBot();self.b=BotGiftClient(TOKEN,private_demo_only=True,transport=self.f)
    def test_available_only_exposes_numeric_ids_prices_and_optional_emoji(self):
        self.assertEqual(self.b.available(), [{"id": GIFT_ID, "stars": 15}])
        self.assertEqual(len(self.f.calls), 1)
        self.f.gift["sticker"]["emoji"] = "🚀"
        self.assertEqual(self.b.available(), [{"id": GIFT_ID, "stars": 15, "emoji": "🚀"}])
        self.f.gift["id"] = "../file"
        self.assertEqual(self.b.available(), [])

    def test_static_fallback_only_for_pinned_rocket_and_no_expression_in_output(self):
        from gift_importer.bot_api import _static_rocket
        with self.assertRaises(ImportFailure):
            _static_rocket(self.f.tgs["regular_fixture"])
        doc = json.loads(gzip.decompress(self.f.tgs["regular_fixture"]))
        end = {"a": 0, "k": 76, "x": "never evaluated"}
        shapes = [{"it": [{}, {"e": end}]}]
        doc["assets"] = [{"id": "test", "layers": [{"ty": 4, "shapes": shapes} for _ in range(12)]}]
        for layer in doc["assets"][0]["layers"][:11]:
            layer["shapes"] = []
        raw = gzip.compress(json.dumps(doc).encode(), mtime=0)
        self.f.tgs["regular_fixture"] = raw
        self.f.gift["sticker"]["file_size"] = len(raw)
        with self.assertRaisesRegex(ImportFailure, "lottie_expression"):
            self.b.regular(GIFT_ID, "Rocket", static_fallback=True)
        with patch("gift_importer.bot_api.ROCKET_TGS_SHA256", hashlib.sha256(raw).hexdigest()):
            m, assets = self.b.regular(GIFT_ID, "Rocket", static_fallback=True)
        self.assertNotIn(b"never evaluated", assets["animation"].lottie)
        self.assertEqual(m["animation"]["original_tgs_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertNotEqual(m["animation"]["source_tgs"]["sha256"], hashlib.sha256(raw).hexdigest())

    def test_require_attestation_and_token(self):
        with self.assertRaisesRegex(ImportFailure,"private_demo_attestation_required"):
            BotGiftClient(TOKEN,private_demo_only=False,transport=self.f)
        with self.assertRaisesRegex(ImportFailure,"missing_or_invalid_bot_token"):
            BotGiftClient("",private_demo_only=True,transport=self.f)
        self.assertNotIn(TOKEN,repr(self.b))
        self.assertEqual(self.f.calls,[])
    def test_regular_exact_visual_and_output(self):
        m,a=self.b.regular(GIFT_ID,"Original regular label")
        self.assertEqual(self.f.calls,[("getAvailableGifts",{}),("getFile",{"file_id":"regular_fixture"}),("download","regular_fixture")])
        self.assertEqual(m["stars"],15)
        self.assertEqual(m["title"],"Original regular label")
        self.assertIs(m["test_only"],True)
        self.assertEqual(m["provenance"],"synthetic-fixture")
        self.assertIs(m["source_evidence"]["live_authenticated_api_used"],False)
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/"new";p=save_recording(out,m,a)
            doc=p.read_bytes()
            for s in (TOKEN,SECRET,GIFT_ID,"regular_fixture","CUSTOM_EMOJI_SHOULD_NOT_EXPORT"):
                self.assertNotIn(s.encode(),doc)
            self.assertEqual(gzip.decompress((out/"animation.tgs").read_bytes()),(out/"animation.json").read_bytes())
            self.assertEqual(hashlib.sha256((out/"animation.tgs").read_bytes()).hexdigest(),m["animation"]["catalog_asset_sha256"])
    def test_collectible_actual_shape_and_privacy(self):
        m,a=self.b.collectible(UNIQUE)
        self.assertEqual([x[0] for x in self.f.calls],["getUniqueGift","getFile","download","getFile","download"])
        self.assertEqual(m["title"],"Original gift demo")
        self.assertEqual(m["backdrop"]["pattern_color"],0xABCDEF)
        self.assertEqual(m["model_name"],"Fixture Model")
        self.assertEqual(m["pattern_name"],"Fixture Symbol")
        self.assertEqual(m["source_evidence"]["verified_fixture_visual_attributes"]["backdrop"],"Fixture Blue")
        self.assertNotIn("verified_public_visual_attributes",m["source_evidence"])
        with tempfile.TemporaryDirectory() as d:
            p=save_recording(Path(d)/"new",m,a)
            doc=p.read_bytes()
            for s in (TOKEN,SECRET,GIFT_ID,UNIQUE,"model_fixture","symbol_fixture","CUSTOM_EMOJI_SHOULD_NOT_EXPORT","owner","publisher_chat","file_unique_id"):
                # rights caveat legitimately says ownership, not actual owner key.
                if s=="owner": continue
                self.assertNotIn(s.encode(),doc)
            self.assertEqual(gzip.decompress((p.parent/"pattern.tgs").read_bytes()),(p.parent/"pattern.json").read_bytes())
    def test_collectible_name_mismatch_no_file_download(self):
        self.f.unique["name"]="Different-42"
        with self.assertRaisesRegex(ImportFailure,"bot_unique_gift_name_mismatch"):
            self.b.collectible(UNIQUE)
        self.assertEqual([x[0] for x in self.f.calls],["getUniqueGift"])
    def test_unsafe_unique_name_preflight(self):
        with self.assertRaisesRegex(ImportFailure,"invalid_bot_unique_gift_name"):
            self.b.collectible("https://t.me/nft/"+UNIQUE)
        self.assertEqual(self.f.calls,[])
    def test_missing_regular_no_file_download(self):
        with self.assertRaisesRegex(ImportFailure,"bot_regular_gift_missing_or_ambiguous"):
            self.b.regular("missing","demo")
        self.assertEqual([x[0] for x in self.f.calls],["getAvailableGifts"])
    def test_invalid_regular_star_count(self):
        self.f.gift["star_count"]=True
        with self.assertRaisesRegex(ImportFailure,"invalid_bot_gift_stars"):
            self.b.regular(GIFT_ID,"demo")
        self.assertEqual(len(self.f.calls),1)
    def test_invalid_backdrop_early(self):
        self.f.unique["backdrop"]["colors"]["symbol_color"]=-1
        with self.assertRaisesRegex(ImportFailure,"invalid_backdrop_rgb"): self.b.collectible(UNIQUE)
        self.assertEqual(len(self.f.calls),1)
    def test_unsupported_sticker_format(self):
        self.f.unique["symbol"]["sticker"]["is_video"]=True
        with self.assertRaisesRegex(ImportFailure,"unsupported_bot_sticker_format"):
            self.b.collectible(UNIQUE)
        self.assertEqual(len(self.f.calls),1)
    def test_optional_size_still_bounded(self):
        del self.f.gift["sticker"]["file_size"]
        self.f.file_info_mutator=lambda x:{k:v for k,v in x.items() if k!="file_size"}
        m,a=self.b.regular(GIFT_ID,"demo")
        self.assertEqual(m["animation"]["catalog_asset_size"],len(a["animation"].tgs))
    def test_wrong_file_identity_no_download(self):
        self.f.file_info_mutator=lambda x:{**x,"file_unique_id":"different"}
        with self.assertRaisesRegex(ImportFailure,"bot_file_identity_mismatch"): self.b.regular(GIFT_ID,"demo")
        self.assertEqual(len(self.f.calls),2)
    def test_mismatch_declared_size_no_download(self):
        self.f.file_info_mutator=lambda x:{**x,"file_size":x["file_size"]+1}
        with self.assertRaisesRegex(ImportFailure,"bot_file_size_mismatch"): self.b.regular(GIFT_ID,"demo")
        self.assertEqual(len(self.f.calls),2)
    def test_wrong_download_size(self):
        self.f.file_override=b"x"
        with self.assertRaisesRegex(ImportFailure,"bot_file_size_mismatch"): self.b.regular(GIFT_ID,"demo")
    def test_over_limit_metadata(self):
        self.f.gift["sticker"]["file_size"]=MAX_BYTES+1
        with self.assertRaisesRegex(ImportFailure,"asset_size_limit"): self.b.regular(GIFT_ID,"demo")
        self.assertEqual(len(self.f.calls),1)
    def test_wrong_lottie_dimensions(self):
        self.f.gift["sticker"]["width"]=100
        with self.assertRaisesRegex(ImportFailure,"bot_sticker_dimension_mismatch"): self.b.regular(GIFT_ID,"demo")
    def test_paths_rejected_before_fetch(self):
        for bad in ("../foo.tgs","/etc/passwd","stickers/..","stickers/%2e%2e/a","https://example.com/a","//host/x","C:\\a","a?token=bad","a#f","a//b","a\\b"):
            with self.subTest(path=bad):
                with self.assertRaisesRegex(ImportFailure,"unsafe_bot_file_path"): file_path(bad)
                self.f.file_info_mutator=lambda x:{**x,"file_path":bad}
                self.f.calls=[]
                with self.assertRaisesRegex(ImportFailure,"unsafe_bot_file_path"): self.b.regular(GIFT_ID,"demo")
                self.assertEqual(len(self.f.calls),2)
        self.assertEqual(file_path("stickers/file_1.tgs"),"stickers/file_1.tgs")
    def test_transport_url_origin_and_read_only(self):
        self.assertTrue(_url_ok(ROOT+"/bot"+TOKEN+"/getFile","POST"))
        self.assertTrue(_url_ok(ROOT+"/file/bot"+TOKEN+"/stickers/file_1.tgs","GET"))
        for url,method in ((ROOT+"/bot"+TOKEN+"/sendGift","POST"),(ROOT+"/bot"+TOKEN+"/getUpdates","POST"),
          (ROOT+"/bot"+TOKEN+"/getFile","GET"),("http://api.telegram.org/bot"+TOKEN+"/getFile","POST"),
          ("https://api.telegram.org.example.org/bot"+TOKEN+"/getFile","POST"),
          ("https://api.telegram.org@evil.test/bot"+TOKEN+"/getFile","POST"),
          (ROOT+"/file/bot"+TOKEN+"/../x","GET"),(ROOT+"/bot"+TOKEN+"/getFile?foo=1","POST")):
            self.assertFalse(_url_ok(url,method))
            with self.assertRaisesRegex(ImportFailure,"unsafe_bot_api_request"): HTTPSBotTransport().request(method,url,None,100)
    def test_http_error_url_redacted(self):
        t=HTTPSBotTransport()
        url=ROOT+"/bot"+TOKEN+"/getFile"
        with patch.object(t._opener,"open",side_effect=urllib.error.HTTPError(url,403,TOKEN,{},io.BytesIO(TOKEN.encode()))):
            with self.assertRaisesRegex(ImportFailure,"bot_api_http_403") as got:
                t.request("POST",url,b"{}",100)
            self.assertNotIn(TOKEN,str(got.exception))
    def test_redirect_denied_and_not_forwarded(self):
        from gift_importer.bot_api import _NoRedirect
        with self.assertRaisesRegex(ImportFailure,"bot_api_redirect_denied"):
            _NoRedirect().redirect_request(None,None,302,TOKEN,{},"https://other.invalid/"+TOKEN)
    def test_api_error_and_duplicate_json_redacted(self):
        self.f.api_override=json.dumps({"ok":False,"error_code":429,"description":SECRET}).encode()
        with self.assertRaisesRegex(ImportFailure,"bot_api_error_429") as got: self.b.regular(GIFT_ID,"demo")
        self.assertNotIn(SECRET,str(got.exception))
        self.f.api_override=b'{"ok":true,"ok":false}'
        with self.assertRaisesRegex(ImportFailure,"duplicate_api_json_key"): self.b.regular(GIFT_ID,"demo")
    def test_secret_in_response_rejected(self):
        self.f.gift["extra"]=TOKEN
        with self.assertRaisesRegex(ImportFailure,"bot_api_secret_in_response"): self.b.regular(GIFT_ID,"demo")
    def test_transport_exception_string_never_forwarded(self):
        class F:
            def request(self,*a): raise RuntimeError(ROOT+"/bot"+TOKEN+"/getFile")
        b=BotGiftClient(TOKEN,private_demo_only=True,transport=F())
        with self.assertRaisesRegex(ImportFailure,"bot_api_transport_error") as got: b.regular(GIFT_ID,"demo")
        self.assertNotIn(TOKEN,str(got.exception))
    def test_output_overwrite_and_forged_provenance(self):
        m,a=self.b.regular(GIFT_ID,"demo")
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"new";save_recording(p,m,a)
            original=(p/"regular.json").read_bytes()
            with self.assertRaisesRegex(ImportFailure,"recording_output_failed"): save_recording(p,m,a)
            self.assertEqual((p/"regular.json").read_bytes(),original)
            forged={**m,"provenance":PROVENANCE}
            with self.assertRaisesRegex(ImportFailure,"invalid_bot_recording_provenance"): save_recording(Path(d)/"forged",forged,a)
            extra={**m,"owner":SECRET}
            with self.assertRaisesRegex(ImportFailure,"invalid_bot_recording_schema"): save_recording(Path(d)/"bad",extra,a)
            tampered=copy.deepcopy(m);tampered["animation"]["sha256"]="0"*64
            with self.assertRaisesRegex(ImportFailure,"bot_recording_asset_mismatch"):save_recording(Path(d)/"tampered",tampered,a)
    def test_cli_fixture_entrypoint(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            p=Path(d)/"new"
            rc=main(["collectible","--name",UNIQUE,"--output",str(p),"--private-demo-only"], transport=self.f,token=TOKEN)
            self.assertEqual(rc,0)
            self.assertEqual(json.loads(out.getvalue())["provenance"],"synthetic-fixture")
            self.assertNotIn(TOKEN,out.getvalue()+err.getvalue())
            self.assertEqual(json.loads((p/"collectible.json").read_text())["provenance"],"synthetic-fixture")
    def test_cli_accidental_token_argument_redacted(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            with self.assertRaises(SystemExit) as got:
                main(["--token",TOKEN,"regular","--id",GIFT_ID,"--title","demo","--output","new","--private-demo-only"], transport=self.f)
                self.assertEqual(got.exception.code,2)
            self.assertNotIn(TOKEN,err.getvalue())
            self.assertEqual(self.f.calls,[])
    def test_cli_no_token_from_empty_env(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,{"TELEGRAM_BOT_TOKEN":""}), contextlib.redirect_stderr(io.StringIO()) as err:
            p=Path(d)/"new"
            rc=main(["regular","--id",GIFT_ID,"--title","demo","--output",str(p),"--private-demo-only"],transport=self.f)
            self.assertEqual(rc,1);self.assertEqual(json.loads(err.getvalue())["error"],"missing_or_invalid_bot_token")
            self.assertFalse(p.exists());self.assertEqual(self.f.calls,[])
if __name__=="__main__":unittest.main()
