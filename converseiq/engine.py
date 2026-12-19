import hashlib, re, time, datetime
from fastapi import HTTPException
from .db import *
from .security import safe_text, require
from .retrieval import build_context
from . import provider
ACTIVE=('queued','running','awaiting_approval')
def scope(s,kind):
    value={'llm':[s.integration_tenant,s.llm_url,s.llm_model,s.input_price,s.output_price], 'mcp':[s.integration_tenant,s.mcp_url]} .get(kind,[])
    return hashlib.sha256(dump(value).encode()).hexdigest()
def get_session(c,p,session):
    r=c.execute('SELECT * FROM sessions WHERE id=? AND tenant=? AND owner=?',(session,p.tenant,p.sub)).fetchone()
    if not r: raise HTTPException(404,'Session not found')
    return r
def enqueue(db,s,p,session,key,body,mode):
    require(p,'admin','operator','reviewer')
    body=safe_text(body.strip())
    if not body: raise HTTPException(422,'Empty message')
    with db.connect(True) as c:
        sess=get_session(c,p,session)
        digest=hashlib.sha256(dump([body,mode]).encode()).hexdigest()
        old=c.execute('SELECT id,request_hash FROM jobs WHERE session=? AND request_key=?',(session,key)).fetchone()
        if old:
            if old['request_hash']!=digest: raise HTTPException(409,'Idempotency key reused with different input')
            return old['id']
        if c.execute("SELECT 1 FROM jobs WHERE session=? AND status IN ('queued','running','awaiting_approval')",(session,)).fetchone(): raise HTTPException(409,'Conversation has a pending turn')
        if c.execute("SELECT count(*) FROM jobs WHERE tenant=? AND status IN ('queued','running','awaiting_approval')",(p.tenant,)).fetchone()[0]>=30: raise HTTPException(429,'Tenant queue full')
        if c.execute('SELECT count(*) FROM messages WHERE session=?',(session,)).fetchone()[0]>=500: raise HTTPException(409,'Conversation limit reached; start a new conversation')
        kind='chat'
        if body.startswith('/ticket '): kind='ticket'; body_arg=body[8:].strip()
        elif body.startswith('/status '): kind='status'; body_arg=body[8:].strip()
        elif body.startswith('/mcp '): kind='mcp'; body_arg=body[5:].strip()
        else: body_arg=body; kind='llm' if mode=='model' else 'chat'
        if not body_arg: raise HTTPException(422,'Empty tool argument')
        if kind in ('llm','mcp'):
            if sess['classification']!='synthetic' or p.tenant!=s.integration_tenant: raise HTTPException(403,'External calls restricted to configured synthetic tenant conversations')
            if not getattr(s,kind+'_url'): raise HTTPException(409,'Integration disabled')
        context=build_context(c,sess,body_arg)
        context['scope']=scope(s,kind)
        # Send only bounded context; never include personal memories in synthetic sessions.
        if kind=='llm':
            while context['history'] and provider.estimate(provider.prompt(context,body_arg))>16000: context['history'].pop(0)
            while context['evidence'] and provider.estimate(provider.prompt(context,body_arg))>16000: context['evidence'].pop()
            if provider.estimate(provider.prompt(context,body_arg))>16000: raise HTTPException(422,'Model context exceeds configured limit')
        j=uid(); t=now()
        status='awaiting_approval' if kind in ('ticket','llm','mcp') else 'queued'
        c.execute('INSERT INTO jobs(id,tenant,owner,session,request_key,request_hash,kind,input,context,status,created,updated,deadline) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',(j,p.tenant,p.sub,session,key,digest,kind,body_arg,dump(context),status,t,t,t+3600 if status=='awaiting_approval' else t+90))
        c.execute('INSERT INTO messages(id,session,role,body,created) VALUES(?,?,?,?,?)',(uid(),session,'user',body,t))
        if status=='awaiting_approval':
            c.execute('INSERT INTO approvals(id,job,tenant,requester,decision,created) VALUES(?,?,?,?,?,?)',(uid(),j,p.tenant,p.sub,'pending',t))
        trace(c,p.tenant,j,'context_pinned',f"history={len(context['history'])}, evidence={len(context['evidence'])}")
        audit(c,p,'turn_created',j)
        return j
def review(db,p,aid,approve):
    require(p,'admin','reviewer')
    with db.connect(True) as c:
        a=c.execute('SELECT a.*,j.status,j.deadline FROM approvals a JOIN jobs j ON j.id=a.job WHERE a.id=? AND a.tenant=?',(aid,p.tenant)).fetchone()
        if not a: raise HTTPException(404,'Approval not found')
        if a['requester']==p.sub: raise HTTPException(403,'Independent approval required')
        if a['decision']!='pending' or a['status']!='awaiting_approval' or a['deadline']<now(): raise HTTPException(409,'Approval no longer pending')
        t=now()
        c.execute('UPDATE approvals SET decision=?,reviewer=?,decided=? WHERE id=?',('approved' if approve else 'rejected',p.sub,t,aid))
        c.execute('UPDATE jobs SET status=?,updated=?,deadline=? WHERE id=?',('queued' if approve else 'rejected',t,t+90,a['job']))
        audit(c,p,'approval_granted' if approve else 'approval_rejected',a['job'])
def evaluate(body,evidence,kind):
    ids={e['id'] for e in evidence}
    cited=set(re.findall(r'\[([a-f0-9]{32}:\d+)\]',body))
    return {'citation_ids_valid':cited<=ids,'cited_count':len(cited),'available_evidence':len(ids),'abstained':body.startswith('I could not find'), 'requires_human_review':kind in ('llm','mcp'),'nonempty':bool(body.strip()),'semantic_accuracy':'not automatically verified'}
def deterministic(j,ctx):
    q=j['input']; evidence=ctx['evidence']; memory={m['key']:m['value'] for m in ctx['memory']}
    if 'preference' in q.lower() or 'remember' in q.lower():
        if memory: return 'Your saved preferences:\n'+'\n'.join(f"- {k}: {v}" for k,v in memory.items())
    if not evidence: 
        if q.lower().strip() in ('hi','hello','hey'): return 'Hello! I can look up approved enterprise knowledge, recall your saved preferences, or request a support ticket. What would you like to do?'
        return 'I could not find relevant approved knowledge for this question. Try a more specific term or ask your administrator to add a source.'
    heading='Here is what I found in your approved knowledge:'
    if memory.get('tone')=='concise': evidence=evidence[:1]
    return heading+'\n\n'+'\n\n'.join(f"{e['title']} [{e['id']}]\n{e['excerpt']}" for e in evidence)
def complete(c,j,body,ctx,actual=None,a=None,b=None):
    result={'answer':body,'evidence':ctx['evidence'],'evaluation':evaluate(body,ctx['evidence'],j['kind'])}
    t=now()
    c.execute("UPDATE jobs SET status='completed',result=?,updated=?,latency_ms=?,actual=?,input_tokens=?,output_tokens=? WHERE id=?",(dump(result),t,int((t-j['claimed'])*1000),actual,a,b,j['id']))
    c.execute('INSERT INTO messages(id,session,role,body,citations,created) VALUES(?,?,?,?,?,?)',(uid(),j['session'],'assistant',body,dump(ctx['evidence']),t))
    trace(c,j['tenant'],j['id'],'evaluated','Structural checks recorded')
def sweep(c):
    t=now()
    for r in c.execute("SELECT id,tenant FROM jobs WHERE status IN ('queued','running','awaiting_approval') AND deadline<?",(t,)).fetchall():
        c.execute("UPDATE jobs SET status='expired',error='Execution deadline elapsed',updated=? WHERE id=?",(t,r['id']))
        c.execute("UPDATE approvals SET decision='expired' WHERE job=? AND decision='pending'",(r['id'],))
        trace(c,r['tenant'],r['id'],'expired')
def run_one(db,s):
    with db.connect(True) as c:
        sweep(c)
        j=c.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY created LIMIT 1").fetchone()
        if not j: return False
        c.execute("UPDATE jobs SET status='running',claimed=?,updated=? WHERE id=?",(now(),now(),j['id']))
        j=dict(c.execute('SELECT * FROM jobs WHERE id=?',(j['id'],)).fetchone()); ctx=load(j['context'])
        trace(c,j['tenant'],j['id'],'claimed',j['kind'])
        if j['kind'] in ('ticket','llm','mcp'):
            a=c.execute("SELECT * FROM approvals WHERE job=? AND decision='approved'",(j['id'],)).fetchone()
            if not a or a['reviewer']==j['owner'] or ctx['scope']!=scope(s,j['kind']):
                c.execute("UPDATE jobs SET status='failed',error='Approval or integration scope invalid',updated=? WHERE id=?",(now(),j['id'])); return True
        if j['kind'] in ('ticket','status','chat'):
            if j['kind']=='ticket':
                tid=uid()
                c.execute('INSERT INTO tickets VALUES(?,?,?,?,?,?)',(tid,j['tenant'],j['owner'],j['id'],j['input'],now()))
                body='Local support ticket created: '+tid+'. No external ticketing system was contacted.'
            elif j['kind']=='status':
                ticket=c.execute('SELECT * FROM tickets WHERE tenant=? AND owner=? AND id=?',(j['tenant'],j['owner'],j['input'])).fetchone()
                body='Local ticket '+ticket['id']+' is open: '+ticket['summary'] if ticket else 'No accessible ticket found.'
            else: body=deterministic(j,ctx)
            complete(c,j,body,ctx); return True
        if j['kind']=='llm':
            messages=provider.prompt(ctx,j['input']); a_est=provider.estimate(messages); limit=512
            charge=a_est*s.input_price+limit*s.output_price
            day=datetime.datetime.now(datetime.timezone.utc).date().isoformat()
            row=c.execute('SELECT amount FROM ledger WHERE tenant=? AND day=?',(j['tenant'],day)).fetchone()
            if charge+(row['amount'] if row else 0)>s.daily_budget:
                c.execute("UPDATE jobs SET status='failed',error='Daily model budget exceeded',updated=? WHERE id=?",(now(),j['id'])); return True
            c.execute('INSERT INTO ledger VALUES(?,?,?) ON CONFLICT(tenant,day) DO UPDATE SET amount=amount+excluded.amount',(j['tenant'],day,charge))
            c.execute('UPDATE jobs SET reserved=? WHERE id=?',(charge,j['id']))
            trace(c,j['tenant'],j['id'],'budget_reserved',str(charge))
    # External call outside DB lock. No automatic retry: outcome can be unknown.
    try:
        if j['kind']=='llm':
            body,a,b=provider.call_llm(s,messages,limit)
            actual=a*s.input_price+b*s.output_price if a is not None else None
            if actual is not None and actual>charge: 
                body='Model usage exceeded the reserved budget; output withheld for review.'
                # Charge additional reported usage, even if provider exceeded reservation.
                with db.connect(True) as c: c.execute('UPDATE ledger SET amount=amount+? WHERE tenant=? AND day=?',(actual-charge,j['tenant'],day))
            body='Model draft (requires review):\n'+body
        else: body='Unverified external MCP result (requires review):\n'+provider.call_mcp(s,j['input']); a=b=actual=None
        with db.connect(True) as c:
            current=c.execute('SELECT status,deadline FROM jobs WHERE id=?',(j['id'],)).fetchone()
            if current and current['status']=='running' and current['deadline']>=now(): complete(c,j,body,ctx,actual,a,b)
    except Exception:
        with db.connect(True) as c:
            c.execute("UPDATE jobs SET status='failed',error='External call failed or outcome unknown; no automatic retry',updated=? WHERE id=? AND status='running'",(now(),j['id']))
            trace(c,j['tenant'],j['id'],'external_failure')
    return True
