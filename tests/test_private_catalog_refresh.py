import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from private_catalog_refresh import refresh

class PrivateRefreshTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.source=self.root/"fixture.csv"
        self.state=self.root/"state.private.json"
    def tearDown(self):
        self.temp.cleanup()
    def put(self,text):
        self.source.write_text("row_id,title,summary\n"+text,encoding="utf-8")
    def run_refresh(self,time):
        return refresh(self.source,self.state,"fixture-sheet",time)
    def read(self):
        return json.loads(self.state.read_text())
    def test_add_edit_replay_reorder_and_revert(self):
        self.put("A,First,Private fixture\n")
        self.assertTrue(self.run_refresh("t1"))
        first=self.read(); a=first["current"]["fixture-sheet:A"]
        self.put("A,First,Private fixture\nB,Second,Example\n")
        self.assertTrue(self.run_refresh("t2"));second=self.read()
        self.assertEqual(second["current"]["fixture-sheet:A"],a)
        self.assertEqual(len(second["revisions"]),2)
        b=second["current"]["fixture-sheet:B"]
        self.put("A,First revised,Private fixture edited\nB,Second,Example\n")
        self.assertTrue(self.run_refresh("t3"));third=self.read()
        self.assertEqual(third["current"]["fixture-sheet:B"],b)
        self.assertNotEqual(third["current"]["fixture-sheet:A"],a)
        self.assertEqual(len(third["revisions"]),3)
        before=self.state.read_bytes()
        self.assertFalse(self.run_refresh("t4"));self.assertEqual(before,self.state.read_bytes())
        self.put("B,Second,Example\nA,First revised,Private fixture edited\n")
        self.assertFalse(self.run_refresh("t5"));self.assertEqual(before,self.state.read_bytes())
        self.put("A,First,Private fixture\nB,Second,Example\n")
        self.assertTrue(self.run_refresh("t6"));self.assertEqual(self.read()["current"]["fixture-sheet:A"],a)
        self.assertEqual(len(self.read()["revisions"]),3)
        self.assertEqual(self.read()["visibility"],"private")
    def test_duplicate_malformed_and_missing_source_keep_last_good(self):
        self.put("A,First,Private fixture\n");self.run_refresh("t1")
        before=self.state.read_bytes()
        for bad in ("A,First,x\nA,Second,y\n","A,Only two\n","A,First,x,extra\n","A,,x\n"):
            self.put(bad)
            with self.assertRaises(ValueError):self.run_refresh("t2")
            self.assertEqual(before,self.state.read_bytes())
        self.source.unlink()
        with self.assertRaises(FileNotFoundError):self.run_refresh("t3")
        self.assertEqual(before,self.state.read_bytes())
    def test_repo_paths_and_cross_source_rejected(self):
        self.put("A,First,Private fixture\n");self.run_refresh("t1")
        before=self.state.read_bytes()
        with self.assertRaises(ValueError):refresh(self.source,self.state,"different-source","t2")
        self.assertEqual(before,self.state.read_bytes())
        with self.assertRaises(ValueError):refresh(self.source,Path(__file__).resolve().parent/"never-write.private.json","fixture-sheet","t2")
