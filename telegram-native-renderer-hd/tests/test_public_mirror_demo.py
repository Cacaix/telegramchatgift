"""Structural tests for exact local TGS transport, not catalog art/provenance."""
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec=importlib.util.spec_from_file_location('public_mirror_demo',Path(__file__).resolve().parents[1]/'scripts/prepare-public-mirror-demo.py')
demo=importlib.util.module_from_spec(spec);spec.loader.exec_module(demo)

class PublicMirrorTransportTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name).resolve()
        self.decoded=json.dumps({'w':512,'h':512,'fr':60,'ip':0,'op':4,'assets':[],'layers':[]}).encode()
        self.raw=gzip.compress(self.decoded)
        self.path=self.root/'test-only.tgs'
        self.path.write_bytes(self.raw)
        sha=lambda b:hashlib.sha256(b).hexdigest()
        self.entry={'source_tgs':{'path':self.path.name,'size':len(self.raw),'sha256':sha(self.raw)},
                    'catalog_asset_size':len(self.raw),'catalog_asset_sha256':sha(self.raw),'sha256':sha(self.decoded),'size':len(self.decoded),
                    'timeline':{'width':512,'height':512,'fps':60,'in_point':0,'out_point':4}}
    def tearDown(self):
        self.temp.cleanup()
    def test_exact_bytes(self):
        self.assertEqual((self.raw,self.decoded),demo.checked_original(self.root,self.entry))
    def test_tampered_compressed_byte(self):
        self.path.write_bytes(bytes([self.raw[0]^1])+self.raw[1:])
        with self.assertRaises(ValueError):demo.checked_original(self.root,self.entry)
    def test_wrong_decoded_hash(self):
        self.entry['sha256']='0'*64
        with self.assertRaises(ValueError):demo.checked_original(self.root,self.entry)
    def test_wrong_timeline(self):
        self.entry['timeline']['in_point']=1
        with self.assertRaises(ValueError):demo.checked_original(self.root,self.entry)
    def test_path_escape(self):
        self.entry['source_tgs']['path']='../test-only.tgs'
        with self.assertRaises(ValueError):demo.checked_original(self.root,self.entry)
    def test_symlink(self):
        (self.root/'link.tgs').symlink_to(self.path);self.entry['source_tgs']['path']='link.tgs'
        with self.assertRaises(ValueError):demo.checked_original(self.root,self.entry)
    def test_overwrite_denied(self):
        output=self.root/'existing';output.mkdir()
        (output/'sentinel').write_text('keep')
        with self.assertRaises(ValueError):demo.prepare(self.root,'regular',output)
        self.assertEqual('keep',(output/'sentinel').read_text())
    def test_external_asset_reference(self):
        data=json.dumps({'w':512,'h':512,'fr':60,'ip':0,'op':4,'assets':[{'p':'http://example.invalid/x.png'}]}).encode()
        raw=gzip.compress(data);self.path.write_bytes(raw)
        sha=lambda b:hashlib.sha256(b).hexdigest()
        self.entry.update(catalog_asset_size=len(raw),catalog_asset_sha256=sha(raw),sha256=sha(data),size=len(data))
        self.entry['source_tgs'].update(size=len(raw),sha256=sha(raw))
        with self.assertRaises(ValueError):demo.checked_original(self.root,self.entry)
if __name__=='__main__':unittest.main()
