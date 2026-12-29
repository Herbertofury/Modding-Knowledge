import hashlib, json, pathlib, sys, tempfile, unittest, copy
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'tools'))
from admit_collection_packs import admit_collection_packs
class TestPacks(unittest.TestCase):
 def setUp(self):
  self.dir=tempfile.TemporaryDirectory();self.addCleanup(self.dir.cleanup);self.root=pathlib.Path(self.dir.name);(self.root/'config').mkdir();(self.root/'data/collections').mkdir(parents=True)
  self.bundle={'games':{},'sources':{},'source_policy_revisions':{},'entities':[],'observations':[]}
  self.p={'schema':'athena-reviewed-observations-v1','games':{'sims4':'The Sims 4'},'sources':{'test':'https://example.org/'},'source_policy_revisions':{'test':'v1'},'entities':[{'id':'test:mod:1','game_id':'sims4','kind':'mod','name':'Fixture'}],'observations':[{'id':'test:obs','entity_id':'test:mod:1','source_id':'test','source_url':'https://example.org/mod','predicate':'collection_summary','value':'{"summary":"fixture"}','observed_unix':1,'applicable_build':'unverified','mod_version':'unverified','completeness':'partial','policy_revision':'v1'}]}
 def write(self,pin=True):
  raw=json.dumps(self.p).encode();(self.root/'data/collections/test.json').write_bytes(raw)
  conf={'schema':1,'packs':{'test.json':{'sha256_lf':hashlib.sha256(raw).hexdigest() if pin else 'wrong','games':['sims4'],'sources':{'test':{'policy_url':'https://example.org/','revision':'v1','hosts':['example.org'],'allow_retain':True,'allow_publish':True}}}}};(self.root/'config/collection-packs.json').write_text(json.dumps(conf))
 def test_replay_exact(self):
  self.write();admit_collection_packs(self.bundle,self.root);first=copy.deepcopy(self.bundle);admit_collection_packs(self.bundle,self.root);self.assertEqual(first,self.bundle)
 def test_bad_pin(self):
  self.write(False)
  with self.assertRaisesRegex(ValueError,'Unpinned'):admit_collection_packs(self.bundle,self.root)
 def test_private_rejected(self):
  self.p['observations'][0]['value']='{"source":"https://drive.google.com/file/example"}';self.write()
  with self.assertRaisesRegex(ValueError,'Private'):admit_collection_packs(self.bundle,self.root)
 def test_conflicting_id(self):
  self.write();admit_collection_packs(self.bundle,self.root);self.p['entities'][0]['name']='Other';self.write()
  with self.assertRaisesRegex(ValueError,'Conflicting'):admit_collection_packs(self.bundle,self.root)
 def test_unapproved_host(self):
  self.p['observations'][0]['source_url']='https://another.example/mod';self.write()
  with self.assertRaisesRegex(ValueError,'scope'):admit_collection_packs(self.bundle,self.root)
