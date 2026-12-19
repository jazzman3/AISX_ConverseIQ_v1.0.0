from pathlib import Path
from typing import Literal
from fastapi import FastAPI, Depends, HTTPException
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from .config import Settings
from .db import *
from .security import Auth, require, safe_text
from .engine import enqueue, review, get_session
class SessionIn(BaseModel):
    title:str=Field(min_length=1,max_length=100)
    classification:Literal['internal','synthetic']='internal'
class TurnIn(BaseModel):
    text:str=Field(min_length=1,max_length=4000)
    request_key:str=Field(min_length=8,max_length=100,pattern=r'^[a-zA-Z0-9_-]+$')
    mode:Literal['local','model']='local'
class MemoryIn(BaseModel):
    value:str=Field(min_length=1,max_length=300)
class DocIn(BaseModel):
    title:str=Field(min_length=1,max_length=150)
    body:str=Field(min_length=1,max_length=24000)
    classification:Literal['internal','synthetic']='internal'
class ReviewIn(BaseModel): approve:bool
class FeedbackIn(BaseModel):
    rating:int=Field(ge=1,le=5)
    note:str=Field(default='',max_length=1000)
def create_app(settings=None):
    s=(settings or Settings.env()).validate(); db=DB(s.db); auth=Auth(s)
    app=FastAPI(title='AISX ConverseIQ',version='1.0.0',docs_url=None,redoc_url=None,openapi_url=None)
    app.state.db=db; app.state.settings=s
    @app.middleware('http')
    async def protect(request,call_next):
        # Limit actual streamed request bytes, not only Content-Length.
        try:
            if request.method in ('POST','PUT','PATCH'):
                total=0; chunks=[]
                async for chunk in request.stream():
                    total+=len(chunk)
                    if total>131072: return JSONResponse({'detail':'Request too large'},413)
                    chunks.append(chunk)
                body=b''.join(chunks)
                sent=False
                async def receive():
                    nonlocal sent
                    if sent: return {'type':'http.disconnect'}
                    sent=True
                    return {'type':'http.request','body':body,'more_body':False}
                request._receive=receive
                request._body=body
            response=await call_next(request)
        except Exception:
            response=JSONResponse({'detail':'Request processing failed'},500)
        response.headers['Cache-Control']='no-store'
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['X-Frame-Options']='DENY'
        response.headers['Referrer-Policy']='no-referrer'
        response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        return response
    @app.get('/health/live')
    def live(): return {'status':'ok'}
    @app.get('/health/ready')
    def ready():
        with db.connect() as c: c.execute('SELECT 1')
        return {'status':'ready'}
    @app.get('/api/me')
    def me(p=Depends(auth)): return {'tenant':p.tenant,'user':p.sub,'role':p.role,'model_enabled':bool(s.llm_url and p.tenant==s.integration_tenant),'mcp_enabled':bool(s.mcp_url and p.tenant==s.integration_tenant)}
    @app.get('/api/sessions')
    def sessions(p=Depends(auth)):
        with db.connect() as c: return [dict(r) for r in c.execute('SELECT * FROM sessions WHERE tenant=? AND owner=? ORDER BY created DESC LIMIT 100',(p.tenant,p.sub))]
    @app.post('/api/sessions',status_code=201)
    def new(x:SessionIn,p=Depends(auth)):
        require(p,'admin','operator','reviewer')
        with db.connect(True) as c:
            if c.execute('SELECT count(*) FROM sessions WHERE tenant=? AND owner=?',(p.tenant,p.sub)).fetchone()[0]>=100: raise HTTPException(409,'Session limit')
            j=uid(); c.execute('INSERT INTO sessions VALUES(?,?,?,?,?,?)',(j,p.tenant,p.sub,safe_text(x.title),x.classification,now()));audit(c,p,'session_created',j)
        return {'id':j}
    @app.get('/api/sessions/{session}')
    def session_detail(session:str,p=Depends(auth)):
        with db.connect() as c:
            r=get_session(c,p,session)
            msgs=[]
            for m in c.execute('SELECT * FROM messages WHERE session=? ORDER BY created,rowid',(session,)):
                m=dict(m);m['citations']=load(m['citations']);msgs.append(m)
            jobs=[]
            for j in c.execute('SELECT id,kind,status,error,result,created,latency_ms,reserved,actual,input_tokens,output_tokens FROM jobs WHERE session=? ORDER BY created',(session,)):
                j=dict(j);j['result']=load(j['result']) if j['result'] else None;jobs.append(j)
            return {'session':dict(r),'messages':msgs,'jobs':jobs}
    @app.delete('/api/sessions/{session}')
    def delete(session:str,p=Depends(auth)):
        require(p,'admin','operator','reviewer')
        with db.connect(True) as c:
            get_session(c,p,session)
            if c.execute("SELECT 1 FROM jobs WHERE session=? AND status IN ('running','queued','awaiting_approval')",(session,)).fetchone(): raise HTTPException(409,'Active jobs must finish or be cancelled')
            c.execute('DELETE FROM traces WHERE job IN (SELECT id FROM jobs WHERE session=?)',(session,))
            c.execute('DELETE FROM sessions WHERE id=?',(session,));audit(c,p,'session_deleted',session)
        return {'deleted':True}
    @app.post('/api/sessions/{session}/turns',status_code=202)
    def turn(session:str,x:TurnIn,p=Depends(auth)): return {'id':enqueue(db,s,p,session,x.request_key,x.text,x.mode)}
    @app.post('/api/jobs/{job}/cancel')
    def cancel(job:str,p=Depends(auth)):
        require(p,'admin','operator','reviewer')
        with db.connect(True) as c:
            r=c.execute('SELECT status FROM jobs WHERE id=? AND tenant=? AND owner=?',(job,p.tenant,p.sub)).fetchone()
            if not r: raise HTTPException(404,'Job not found')
            if r['status'] not in ('queued','running','awaiting_approval'): raise HTTPException(409,'Job not active')
            c.execute("UPDATE jobs SET status='cancelled',updated=? WHERE id=?",(now(),job));c.execute("UPDATE approvals SET decision='cancelled' WHERE job=? AND decision='pending'",(job,));audit(c,p,'cancelled',job)
        return {'cancelled':True}
    @app.get('/api/jobs/{job}/trace')
    def traces(job:str,p=Depends(auth)):
        with db.connect() as c:
            if not c.execute('SELECT 1 FROM jobs WHERE id=? AND tenant=? AND owner=?',(job,p.tenant,p.sub)).fetchone(): raise HTTPException(404,'Job not found')
            return [dict(r) for r in c.execute('SELECT event,detail,created FROM traces WHERE job=? AND tenant=? ORDER BY id',(job,p.tenant))]
    @app.get('/api/memory')
    def memory(p=Depends(auth)):
        with db.connect() as c: return [dict(r) for r in c.execute('SELECT key,value,updated FROM memory WHERE tenant=? AND owner=? ORDER BY key',(p.tenant,p.sub))]
    @app.put('/api/memory/{key}')
    def set_memory(key:Literal['tone','language','format','interests','name'],x:MemoryIn,p=Depends(auth)):
        require(p,'admin','operator','reviewer')
        with db.connect(True) as c:
            c.execute('INSERT INTO memory VALUES(?,?,?,?,?) ON CONFLICT(tenant,owner,key) DO UPDATE SET value=excluded.value,updated=excluded.updated',(p.tenant,p.sub,key,safe_text(x.value),now()));audit(c,p,'memory_updated',key)
        return {'saved':True}
    @app.delete('/api/memory/{key}')
    def forget(key:str,p=Depends(auth)):
        require(p,'admin','operator','reviewer')
        with db.connect(True) as c: c.execute('DELETE FROM memory WHERE tenant=? AND owner=? AND key=?',(p.tenant,p.sub,key));audit(c,p,'memory_deleted',key)
        return {'deleted':True}
    @app.get('/api/documents')
    def documents(p=Depends(auth)):
        with db.connect() as c: return [dict(r) for r in c.execute('SELECT id,title,classification,version,created FROM documents WHERE tenant=? ORDER BY created DESC LIMIT 500',(p.tenant,))]
    @app.post('/api/documents',status_code=201)
    def add_doc(x:DocIn,p=Depends(auth)):
        require(p,'admin')
        with db.connect(True) as c:
            if c.execute('SELECT count(*) FROM documents WHERE tenant=?',(p.tenant,)).fetchone()[0]>=500: raise HTTPException(409,'Source limit')
            j=uid();title=safe_text(x.title); version=c.execute('SELECT coalesce(max(version),0)+1 FROM documents WHERE tenant=? AND title=?',(p.tenant,title)).fetchone()[0]
            c.execute('INSERT INTO documents VALUES(?,?,?,?,?,?,?)',(j,p.tenant,title,safe_text(x.body),x.classification,version,now()));audit(c,p,'document_added',j)
        return {'id':j,'version':version}
    @app.get('/api/approvals')
    def approvals(p=Depends(auth)):
        require(p,'admin','reviewer')
        with db.connect() as c:
            items=[]
            for row in c.execute("SELECT a.id,a.requester,a.decision,a.created,j.kind,j.input,j.deadline,j.context FROM approvals a JOIN jobs j ON j.id=a.job WHERE a.tenant=? ORDER BY a.created DESC LIMIT 100",(p.tenant,)):
                r=dict(row); ctx=load(r.pop('context'))
                if r['kind']=='llm': r['payload_preview']={'question':r['input'],'context':ctx}
                elif r['kind']=='mcp': r['payload_preview']={'query':r['input']}
                items.append(r)
            return items
    @app.post('/api/approvals/{aid}')
    def approve(aid:str,x:ReviewIn,p=Depends(auth)): review(db,p,aid,x.approve);return {'recorded':True}
    @app.post('/api/jobs/{job}/feedback')
    def feedback(job:str,x:FeedbackIn,p=Depends(auth)):
        require(p,'admin','operator','reviewer')
        with db.connect(True) as c:
            if not c.execute("SELECT 1 FROM jobs WHERE id=? AND tenant=? AND owner=? AND status='completed'",(job,p.tenant,p.sub)).fetchone(): raise HTTPException(404,'Completed job not found')
            c.execute('INSERT INTO feedback VALUES(?,?,?,?,?,?) ON CONFLICT(job) DO UPDATE SET rating=excluded.rating,note=excluded.note,created=excluded.created',(job,p.tenant,p.sub,x.rating,safe_text(x.note),now()));audit(c,p,'feedback_recorded',job)
        return {'saved':True}
    @app.get('/api/dashboard')
    def dashboard(p=Depends(auth)):
        require(p,'admin','reviewer')
        with db.connect() as c:
            tenant=p.tenant
            rows=c.execute('SELECT status,count(*) n FROM jobs WHERE tenant=? GROUP BY status',(tenant,)).fetchall()
            agg=dict(c.execute('SELECT count(*) turns,coalesce(avg(latency_ms),0) avg_latency_ms,coalesce(sum(reserved),0) reserved_microdollars,coalesce(sum(actual),0) known_cost_microdollars,coalesce(sum(input_tokens),0) input_tokens,coalesce(sum(output_tokens),0) output_tokens FROM jobs WHERE tenant=?',(tenant,)).fetchone())
            agg.update(dict(c.execute('SELECT count(*) feedback_count,coalesce(avg(rating),0) avg_rating FROM feedback WHERE tenant=?',(tenant,)).fetchone()))
            agg['states']={r['status']:r['n'] for r in rows}
            agg['sessions']=c.execute('SELECT count(*) FROM sessions WHERE tenant=?',(tenant,)).fetchone()[0]
            agg['docs']=c.execute('SELECT count(*) FROM documents WHERE tenant=?',(tenant,)).fetchone()[0]
            agg['budget_ledger']=[dict(r) for r in c.execute('SELECT day,amount FROM ledger WHERE tenant=? ORDER BY day DESC LIMIT 14',(tenant,))]
            return agg
    @app.get('/api/audit')
    def audit_list(p=Depends(auth)):
        require(p,'admin','reviewer')
        with db.connect() as c: return [dict(r) for r in c.execute('SELECT actor,event,object,created FROM audit WHERE tenant=? ORDER BY id DESC LIMIT 100',(p.tenant,))]
    static=Path(__file__).parent/'static'
    app.mount('/static',StaticFiles(directory=static),name='static')
    @app.get('/')
    def index(): return FileResponse(static/'index.html')
    return app
