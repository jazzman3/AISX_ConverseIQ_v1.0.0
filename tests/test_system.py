import tempfile, unittest, json, time
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from converseiq.app import create_app
from converseiq.config import Settings
from converseiq.engine import run_one
from converseiq.db import now
from converseiq.provider import estimate,prompt
KEYS={r:(r+'x'*32) for r in ['admin','operator','reviewer','viewer','other','peer']}
class System(unittest.TestCase):
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory()
    tokens={v:{'tenant_id':'other' if k=='other' else 'tenant','sub':k,'role':'operator' if k in ('other','peer') else k} for k,v in KEYS.items()}
    self.s=Settings(db=str(Path(self.tmp.name)/'test.db'),auth_mode='demo',tokens_json=json.dumps(tokens),integration_tenant='tenant',llm_url='https://example.invalid/chat',llm_key='test',llm_model='model',mcp_url='https://example.invalid/mcp',mcp_token='test')
    self.app=create_app(self.s);self.c=TestClient(self.app);self.db=self.app.state.db
 def tearDown(self): self.c.close();self.tmp.cleanup()
 def req(self,method,path,body=None,user='operator',code=200):
    r=self.c.request(method,'/api'+path,headers={'Authorization':'Bearer '+KEYS[user]},json=body)
    self.assertEqual(r.status_code,code,r.text);return r.json()
 def session(self,classification='internal',user='operator'):
    return self.req('POST','/sessions',{'title':'test','classification':classification},user,201)['id']
 def doc(self,title='VPN policy',body='VPN access requires MFA.',classification='internal'):
    return self.req('POST','/documents',{'title':title,'body':body,'classification':classification},'admin',201)
 def turn(self,s,text,key='unique-key',mode='local',user='operator',code=202):
    return self.req('POST',f'/sessions/{s}/turns',{'text':text,'request_key':key,'mode':mode},user,code)
 def job(self,s): return self.req('GET',f'/sessions/{s}')['jobs'][-1]
 def approval(self): return self.req('GET','/approvals',user='reviewer')[0]['id']
 def approve(self): self.req('POST','/approvals/'+self.approval(),{'approve':True},'reviewer')
 def test_auth(self):
    self.assertEqual(self.c.get('/api/me').status_code,401)
    self.assertEqual(self.req('GET','/me')['role'],'operator')
 def test_health(self): self.assertEqual(self.c.get('/health/ready').status_code,200)
 def test_ui(self):
    r=self.c.get('/');self.assertEqual(r.status_code,200);self.assertIn('ConverseIQ',r.text);self.assertIn('frame-ancestors',r.headers['content-security-policy'])
 def test_rag(self):
    self.doc();s=self.session();self.turn(s,'VPN');run_one(self.db,self.s);j=self.job(s)
    self.assertIn('requires MFA',j['result']['answer']);self.assertTrue(j['result']['evaluation']['citation_ids_valid'])
 def test_abstention(self):
    s=self.session();self.turn(s,'unknown thing');run_one(self.db,self.s);self.assertTrue(self.job(s)['result']['evaluation']['abstained'])
 def test_followup(self):
    self.doc();s=self.session();self.turn(s,'VPN');run_one(self.db,self.s);self.turn(s,'Tell me more about it','unique-key2');run_one(self.db,self.s);self.assertIn('requires MFA',self.job(s)['result']['answer'])
 def test_memory(self):
    self.req('PUT','/memory/tone',{'value':'concise'});s=self.session();self.turn(s,'What do you remember?');run_one(self.db,self.s);self.assertIn('concise',self.job(s)['result']['answer'])
    self.req('DELETE','/memory/tone');self.assertEqual(self.req('GET','/memory'),[])
 def test_memory_isolation(self):
    self.req('PUT','/memory/name',{'value':'Private'});self.assertEqual(self.req('GET','/memory',user='peer'),[]);self.assertEqual(self.req('GET','/memory',user='other'),[])
 def test_session_isolation(self):
    s=self.session()
    for u in ('peer','other','admin'):self.req('GET','/sessions/'+s,user=u,code=404)
 def test_doc_isolation(self):
    self.doc();self.assertEqual(self.req('GET','/documents',user='other'),[])
 def test_admin_only(self): self.req('POST','/documents',{'title':'x','body':'x'},code=403)
 def test_viewer(self): self.req('POST','/sessions',{'title':'x'},'viewer',403)
 def test_idempotency(self):
    s=self.session();a=self.turn(s,'hello');b=self.turn(s,'hello');self.assertEqual(a,b);self.turn(s,'different',code=409)
 def test_active(self):
    s=self.session();self.turn(s,'hello');self.turn(s,'again','another-key',code=409)
 def test_versions(self):
    self.doc(body='VPN OLD');self.doc(body='VPN NEW');s=self.session();self.turn(s,'VPN');run_one(self.db,self.s);self.assertNotIn('OLD',self.job(s)['result']['answer']);self.assertIn('NEW',self.job(s)['result']['answer'])
 def test_pinned(self):
    self.doc(body='VPN OLD');s=self.session();self.turn(s,'VPN');self.doc(body='VPN NEW');run_one(self.db,self.s);self.assertIn('OLD',self.job(s)['result']['answer'])
 def test_ticket(self):
    s=self.session();j=self.turn(s,'/ticket VPN issue')['id'];self.assertFalse(run_one(self.db,self.s));self.approve();run_one(self.db,self.s);self.assertIn('Local support ticket created',self.job(s)['result']['answer'])
    with self.db.connect() as c: t=c.execute('SELECT id FROM tickets').fetchone()[0]
    self.turn(s,'/status '+t,'another-key');run_one(self.db,self.s);self.assertIn('is open',self.job(s)['result']['answer'])
 def test_self_approval(self):
    s=self.session(user='admin');self.turn(s,'/ticket test',user='admin');a=self.approval();self.req('POST','/approvals/'+a,{'approve':True},'admin',403)
 def test_reject(self):
    s=self.session();self.turn(s,'/ticket test');self.req('POST','/approvals/'+self.approval(),{'approve':False},'reviewer');self.assertFalse(run_one(self.db,self.s));self.assertEqual(self.job(s)['status'],'rejected')
 def test_cancel(self):
    s=self.session();j=self.turn(s,'/ticket test')['id'];self.req('POST','/jobs/'+j+'/cancel');self.assertEqual(self.job(s)['status'],'cancelled');self.assertFalse(run_one(self.db,self.s))
 def test_expire(self):
    s=self.session();j=self.turn(s,'hello')['id']
    with self.db.connect(True) as c:c.execute('UPDATE jobs SET deadline=? WHERE id=?',(now()-1,j))
    self.assertFalse(run_one(self.db,self.s));self.assertEqual(self.job(s)['status'],'expired')
 def test_model_internal_block(self):
    s=self.session();self.turn(s,'hello',mode='model',code=403)
 def test_model_approval_budget(self):
    s=self.session('synthetic');self.turn(s,'hello',mode='model');self.approve()
    with patch('converseiq.provider.call_llm',return_value=('draft',100,10)) as f:run_one(self.db,self.s);f.assert_called_once()
    j=self.job(s);self.assertEqual(j['actual'],280);self.assertGreater(j['reserved'],0);self.assertTrue(j['result']['evaluation']['requires_human_review'])
 def test_budget_block(self):
    self.s.daily_budget=1;s=self.session('synthetic');self.turn(s,'hello',mode='model');self.approve()
    with patch('converseiq.provider.call_llm') as f: run_one(self.db,self.s);f.assert_not_called()
    self.assertEqual(self.job(s)['status'],'failed')
 def test_scope_change(self):
    s=self.session('synthetic');self.turn(s,'hello',mode='model');self.approve();self.s.llm_model='new'
    with patch('converseiq.provider.call_llm') as f: run_one(self.db,self.s);f.assert_not_called()
    self.assertEqual(self.job(s)['status'],'failed')
 def test_synthetic_excludes_internal(self):
    self.doc();self.req('PUT','/memory/name',{'value':'Private name'});s=self.session('synthetic');self.turn(s,'VPN',mode='model');self.approve()
    with patch('converseiq.provider.call_llm',return_value=('draft',100,10)) as f:
        run_one(self.db,self.s);payload=json.dumps(f.call_args.args[1]);self.assertNotIn('requires MFA',payload);self.assertNotIn('Private name',payload)
 def test_mcp(self):
    s=self.session('synthetic');self.turn(s,'/mcp public question');self.approve()
    with patch('converseiq.provider.call_mcp',return_value='external result'):run_one(self.db,self.s)
    self.assertIn('Unverified',self.job(s)['result']['answer'])
 def test_external_failure(self):
    s=self.session('synthetic');self.turn(s,'/mcp public question');self.approve()
    with patch('converseiq.provider.call_mcp',side_effect=RuntimeError('secret')):run_one(self.db,self.s)
    self.assertEqual(self.job(s)['status'],'failed');self.assertNotIn('secret',self.job(s)['error']);self.assertFalse(run_one(self.db,self.s))
 def test_feedback_dashboard(self):
    s=self.session();j=self.turn(s,'hello')['id'];run_one(self.db,self.s);self.req('POST','/jobs/'+j+'/feedback',{'rating':4,'note':'good'});self.assertEqual(self.req('GET','/dashboard',user='admin')['avg_rating'],4)
    self.req('GET','/dashboard',code=403)
 def test_trace(self):
    s=self.session();j=self.turn(s,'hello')['id'];run_one(self.db,self.s);self.assertGreaterEqual(len(self.req('GET','/jobs/'+j+'/trace')),3);self.req('GET','/jobs/'+j+'/trace',user='peer',code=404)
 def test_redaction(self):
    s=self.session();self.turn(s,'email person@example.com');d=self.req('GET','/sessions/'+s);self.assertNotIn('person@example.com',json.dumps(d))
 def test_delete(self):
    s=self.session();self.turn(s,'hello');run_one(self.db,self.s);self.req('DELETE','/sessions/'+s);self.req('GET','/sessions/'+s,code=404)
 def test_limit(self):
    r=self.c.post('/api/sessions',headers={'Authorization':'Bearer '+KEYS['operator']},content='x'*140000);self.assertEqual(r.status_code,413)
if __name__=='__main__':unittest.main()
