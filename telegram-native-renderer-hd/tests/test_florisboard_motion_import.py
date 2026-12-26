"""Structural tests only. Temporary solid-color PNGs are not real keyboard UI."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from PIL import Image

spec=importlib.util.spec_from_file_location('motion_import',Path(__file__).resolve().parents[1]/'scripts/import-florisboard-capture.py')
motion=importlib.util.module_from_spec(spec);spec.loader.exec_module(motion)

class ImportValidation(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        for name,value in [('a.png',20),('b.png',30)]:
            Image.new('RGB',(720,300),(value,0,0)).save(self.root/name)
        self.trace={'source_commit':motion.COMMIT,'release':'v0.5.2','mode':'original-compose-pointer-events',
                    'event_trace_verified':True,'text_commit_verified':False,'duration_ms':900,
                    'navigation':{'included_in_crop':False,'reference_bottom_px':0},
                    'frames':[{'t_ms':0,'path':'a.png'},{'t_ms':100,'path':'b.png'}],
                    'draft_events':[{'t_ms':0,'text':''},{'t_ms':500,'text':'test'}]}
    def tearDown(self):
        self.temp.cleanup()
    def attempt(self,provenance='florisboard-original-compose'):
        p=self.root/'trace.json';p.write_text(json.dumps(self.trace))
        return motion.normalize(p,self.root/'output',provenance,'test-only structural input')
    def assertRejected(self,predicate):
        with self.assertRaises((ValueError,FileNotFoundError)):
            predicate()
        self.assertFalse((self.root/'output').exists())
    def test_android_route_rejected(self):
        self.assertRejected(lambda:self.attempt('florisboard-official-android'))
    def test_source_pin_required(self):
        self.trace['source_commit']='other';self.assertRejected(self.attempt)
    def test_actual_dispatcher_trace_required(self):
        self.trace['event_trace_verified']=False;self.assertRejected(self.attempt)
    def test_not_static(self):
        self.trace['frames'][1]['path']='a.png';self.assertRejected(self.attempt)
    def test_duplicate_pixels_different_file(self):
        Image.new('RGB',(720,300),(20,0,0)).save(self.root/'b.png',compress_level=0)
        self.assertNotEqual((self.root/'a.png').read_bytes(),(self.root/'b.png').read_bytes())
        self.assertRejected(self.attempt)
    def test_alpha_rejected(self):
        Image.new('RGBA',(720,300),(30,0,0,0)).save(self.root/'b.png');self.assertRejected(self.attempt)
    def test_missing_empty_initial_draft(self):
        self.trace['draft_events']=self.trace['draft_events'][1:];self.assertRejected(self.attempt)
    def test_wrong_geometry(self):
        Image.new('RGB',(700,300),(30,0,0)).save(self.root/'b.png');self.assertRejected(self.attempt)
    def test_symlink_rejected(self):
        (self.root/'link.png').symlink_to(self.root/'b.png');self.trace['frames'][1]['path']='link.png';self.assertRejected(self.attempt)
    def test_nonmonotonic(self):
        self.trace['frames'][1]['t_ms']=0;self.assertRejected(self.attempt)
    def test_invalid_mode(self):
        self.trace['mode']='synthetic';self.assertRejected(self.attempt)
    def _multi(self):
        # Structural, disposable evidence only; never presented as native UI.
        self.trace["duration_ms"]=3000
        self.trace["bursts"]=[
            {"start_ms":0,"send_ms":900,"text":"a","draft_events":[{"t_ms":0,"text":""},{"t_ms":500,"text":"a"}]},
            {"start_ms":1600,"send_ms":2500,"text":"b","draft_events":[{"t_ms":1600,"text":""},{"t_ms":2100,"text":"b"}]},
        ]
        self.trace["draft_events"]=[e.copy() for b in self.trace["bursts"] for e in b["draft_events"]]
    def test_burst_send_payload_tamper(self):
        self._multi();self.trace["bursts"][1]["text"]="wrong";self.assertRejected(self.attempt)
    def test_burst_send_too_soon(self):
        self._multi();self.trace["bursts"][0]["send_ms"]=600;self.assertRejected(self.attempt)
    def test_burst_global_trace_tamper(self):
        self._multi();self.trace["draft_events"][1]["text"]="other";self.assertRejected(self.attempt)
    def test_burst_missing_reply_gap(self):
        self._multi();self.trace["bursts"][1]["start_ms"]=1000;self.assertRejected(self.attempt)
    def test_no_overwrite(self):
        out=self.root/'output';out.mkdir();(out/'sentinel').write_text('preserve')
        with self.assertRaises(ValueError):self.attempt()
        self.assertEqual('preserve',(out/'sentinel').read_text())
if __name__=='__main__':unittest.main()
