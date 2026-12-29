import copy,hashlib,json,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from modrinth_publish_gate import changed,fingerprint,should_publish,deployed_fingerprint,validate_failure

class PublishGateTests(unittest.TestCase):
 def setUp(self):
  self.a={'schema':1,'observed_at':'before','policy_revision':'p','projects':[{'id':'p1','title':'Alpha','observed_at':'before','observed_unix':1},{'id':'p2','title':'Beta','observed_at':'before','observed_unix':1}],'creator_memberships':[{'project_id':'p1','id':'a','role':'Maintainer','observed_at':'before','observed_unix':1}]}
 def check(self,b,outcome='success'):
  a=json.dumps(self.a).encode(); c=json.dumps(b).encode(); return changed(a,c,{'outcome':outcome,'dataset_sha256':hashlib.sha256(c).hexdigest(),'project_count':len(b['projects'])})
 def test_timestamp_and_order_not_material(self):
  b=copy.deepcopy(self.a);b['observed_at']='after';b['projects'].reverse()
  for r in b['projects']+b['creator_memberships']:r.update(observed_at='after',observed_unix=2)
  self.assertFalse(self.check(b))
 def test_real_changes(self):
  for key in ['title','updated','license']:
   b=copy.deepcopy(self.a);b['projects'][0][key]='changed';self.assertTrue(self.check(b))
  b=copy.deepcopy(self.a);b['creator_memberships'][0]['role']='Contributor';self.assertTrue(self.check(b))
  b=copy.deepcopy(self.a);b['creator_memberships'].clear();self.assertTrue(self.check(b))
 def test_failure_skips_and_receipt_mismatch_rejected(self):
  b=copy.deepcopy(self.a);b['projects'][0]['title']='changed';self.assertFalse(self.check(b,'failed'))
  with self.assertRaises(ValueError):changed(json.dumps(self.a).encode(),json.dumps(b).encode(),{'outcome':'success','dataset_sha256':'bad'})
 def test_id_collision_rejected(self):
  b=copy.deepcopy(self.a);b['creator_memberships'].append(b['creator_memberships'][0]);self.assertRaises(ValueError,fingerprint,b)

 def test_deployed_reconciliation(self):
  a=json.dumps(self.a).encode();receipt={'outcome':'success','dataset_sha256':hashlib.sha256(a).hexdigest(),'project_count':2};h=fingerprint(self.a)
  self.assertFalse(should_publish(a,a,{'outcome':'failed'},None));self.assertFalse(should_publish(a,a,receipt,h));self.assertTrue(should_publish(a,a,receipt,None));self.assertTrue(should_publish(a,a,receipt,'0'*64));self.assertEqual(deployed_fingerprint(lambda:json.dumps({'modrinth_material_sha256':h}).encode()),h);self.assertIsNone(deployed_fingerprint(lambda:b'not json'))
 def test_failure_receipt_or_real_cooldown_only(self):
  import datetime as dt
  at=dt.datetime(2026,12,29,tzinfo=dt.timezone.utc).timestamp();r={'outcome':'rate_limited','error_type':'RateLimited','last_good_retained':True,'last_attempt_at':dt.datetime.fromtimestamp(at-100,dt.timezone.utc).isoformat(),'retry_not_before_unix':int(at+100)};b=json.dumps(r).encode();self.assertTrue(validate_failure(b,b,at));r['outcome']='failed';c=json.dumps(r).encode();self.assertTrue(validate_failure(b,c,at));self.assertRaises(ValueError,validate_failure,c,c,at);self.assertRaises(ValueError,validate_failure,b,b,at+200)
