"""Structural local transport tests; no API/token/network or real gift art."""
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import subprocess

spec=importlib.util.spec_from_file_location('official_recording',Path(__file__).resolve().parents[1]/'scripts/run-official-bot-gift-recording.py')
recording=importlib.util.module_from_spec(spec);spec.loader.exec_module(recording)

class OfficialSourceGateTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.d=self.root/'source';self.d.mkdir()
        decoded=b'{"test-only":"structural bytes, not actual gift art"}'
        raw=gzip.compress(decoded)
        (self.d/'animation.tgs').write_bytes(raw);(self.d/'animation.json').write_bytes(decoded)
        sha=lambda b:hashlib.sha256(b).hexdigest()
        self.m={'schema':1,'type':'regular','title':'structural fixture','demo_only':True,
            'provenance':recording.PROVENANCE,'private_demo_only':True,'commercial_rights_claimed':False,
            'source_evidence':{'source':'official Telegram Bot API read-only','live_authenticated_api_used':True,'methods':['getAvailableGifts','getFile']},
            'animation':{'path':'animation.json','size':len(decoded),'sha256':sha(decoded),'format':'lottie','catalog_asset_size':len(raw),
                         'catalog_asset_sha256':sha(raw),'catalog_asset_url':'https://core.telegram.org/bots/api#getfile',
                         'source_tgs':{'path':'animation.tgs','size':len(raw),'sha256':sha(raw)}}}
    def tearDown(self):self.temp.cleanup()
    def stage(self):
        p=self.d/'regular.json';p.write_text(json.dumps(self.m))
        return recording.stage_prepared(p,self.root/'dest')
    def assertRejected(self):
        with self.assertRaises((ValueError,KeyError,OSError)):self.stage()
        self.assertFalse((self.root/'dest').exists())
    def test_exact_local_bytes(self):
        out,m=self.stage()
        self.assertEqual(self.m,m);self.assertEqual((self.d/'animation.tgs').read_bytes(),(out.parent/'animation.tgs').read_bytes())
    def test_no_mirror(self):
        self.m["provenance"]="public-third-party-mirror-private-demo";self.assertRejected()
    def test_no_fixture(self):
        self.m["test_only"]=True;self.assertRejected()
    def test_requires_real_provenance(self):
        self.m["source_evidence"]["live_authenticated_api_used"]=False;self.assertRejected()
    def test_no_mutating_method(self):
        self.m["source_evidence"]["methods"].append("sendGift");self.assertRejected()
    def test_no_catalog_method_missing(self):
        self.m["source_evidence"]["methods"]=["getFile"];self.assertRejected()
    def test_no_token_url(self):
        self.m["animation"]["catalog_asset_url"]="https://api.telegram.org/file/bot123456:abcdefghijklmnopqrstuvwxyz/example.tgs";self.assertRejected()
    def test_sensitive_keys_rejected(self):
        self.m["source_evidence"]["file_id"]="test-only";self.assertRejected()
    def test_no_commercial_claim(self):
        self.m["commercial_rights_claimed"]=True;self.assertRejected()
    def test_original_bytes_tampered(self):
        a=self.d/'animation.tgs';raw=a.read_bytes();a.write_bytes(raw[:-1]+bytes([raw[-1]^1]));self.assertRejected()
    def test_decoded_bytes_tampered(self):
        a=self.d/'animation.json';raw=a.read_bytes();a.write_bytes(raw[:-1]+b'x');self.assertRejected()
    def test_symlink_rejected(self):
        a=self.d/'animation.tgs';a.rename(self.d/'other.tgs');a.symlink_to(self.d/'other.tgs');self.assertRejected()
    def test_no_overwrite(self):
        self.stage()
        with self.assertRaises(ValueError):self.stage()
    def test_native_environment_never_contains_token(self):
        e=recording.clean_renderer_env({'TELEGRAM_BOT_TOKEN':'test-only','BOT_TOKEN':'example','TELEGRAM_TOKEN':'unused','PATH':'keep'})
        self.assertEqual({'PATH':'keep'},e)
    def test_acquisition_token_not_in_arguments(self):
        importer=self.root/'trusted';(importer/'gift_importer').mkdir(parents=True);(importer/'gift_importer'/'bot_api_cli.py').touch()
        args=SimpleNamespace(importer=importer,kind='regular',id='123',title='test',prompt_token=False)
        test_token='123456:abcdefghijklmnopqrstuvwxyz'
        with patch.dict(recording.os.environ,{'TELEGRAM_BOT_TOKEN':test_token}),patch.object(recording.subprocess,'run') as proc:
            proc.return_value=subprocess.CompletedProcess([],0,b'{}',b'')
            out,_=recording.run_cli(args,self.root/'acquired')
            self.assertNotIn(test_token,' '.join(proc.call_args.args[0]))
            # run_cli clears its temporary local environment map after return.
            self.assertNotIn('TELEGRAM_BOT_TOKEN',proc.call_args.kwargs['env'])
            self.assertEqual(self.root/'acquired'/'regular.json',out)
if __name__=='__main__':unittest.main()
