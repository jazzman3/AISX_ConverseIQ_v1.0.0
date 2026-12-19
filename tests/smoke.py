"""Optional live localhost smoke, run from repository root with Python."""
import tempfile, subprocess, os, sys, json, time, httpx
from pathlib import Path
root=Path.cwd()
with tempfile.TemporaryDirectory() as d:
 env=dict(os.environ,PYTHONPATH=str(root),CONVERSEIQ_AUTH_MODE='demo',CONVERSEIQ_TOKENS_JSON=json.dumps({'x'*32:{'tenant_id':'aisx-demo','sub':'admin','role':'admin'}}),CONVERSEIQ_DB=str(Path(d)/'smoke.db'))
 subprocess.run([sys.executable,'-m','converseiq.demo','seed'],env=env,check=True)
 p=subprocess.Popen([sys.executable,'-m','uvicorn','converseiq.app:create_app','--factory','--host','127.0.0.1','--port','18765','--no-access-log'],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 w=subprocess.Popen([sys.executable,'-m','converseiq.launch','worker'],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 try:
  with httpx.Client(base_url='http://127.0.0.1:18765',headers={'Authorization':'Bearer '+'x'*32},timeout=3,trust_env=False) as c:
   for _ in range(50):
    try:
     if c.get('/health/ready').status_code==200:break
    except httpx.HTTPError:pass
    time.sleep(.1)
   assert c.get('/').status_code==200
   assert c.get('/static/app.js').status_code==200
   r=c.post('/api/sessions',json={'title':'Smoke test'});r.raise_for_status();sid=r.json()['id']
   r=c.post(f'/api/sessions/{sid}/turns',json={'text':'remote work policy','request_key':'smoke-test-key'});r.raise_for_status()
   for _ in range(30):
    data=c.get(f'/api/sessions/{sid}').json()
    if data['jobs'][-1]['status']=='completed':break
    time.sleep(.2)
   assert 'manager' in data['messages'][-1]['body'],data
   print('Separate Uvicorn + worker HTTP smoke passed; response grounded in seed.')
 finally:
  for process in (p,w):process.terminate()
  for process in (p,w):process.wait(timeout=10)
