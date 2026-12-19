import re, math
STOP=set('a an the is are of to in on for and or with what how can i you my me please tell about do does it this that from'.split())
def terms(s): return set(re.findall(r'[a-z0-9]{2,}',s.lower()))-STOP
def retrieve(c,tenant,q,classification):
    query=terms(q)
    if not query: return []
    rows=c.execute("SELECT d.* FROM documents d WHERE d.tenant=? AND (?='internal' OR d.classification='synthetic') AND NOT EXISTS (SELECT 1 FROM documents newer WHERE newer.tenant=d.tenant AND newer.title=d.title AND newer.classification=d.classification AND newer.version>d.version) ORDER BY d.created DESC LIMIT 500",(tenant,classification)).fetchall()
    found=[]
    for r in rows:
        # bounded passage windows and lexical overlap; title boosted
        for offset in range(0,len(r['body']),700):
            snippet=r['body'][offset:offset+900]
            matches=len(query & terms(snippet))
            score=matches+0.65*len(query & terms(r['title']))
            if score>0: found.append((score, r['id'],offset,{'id':f"{r['id']}:{offset}",'document_id':r['id'],'title':r['title'],'version':r['version'],'offset':offset,'excerpt':snippet,'classification':r['classification']}))
    found.sort(key=lambda x:(-x[0],x[1],x[2]))
    return [v[3] for v in found[:4]]
def build_context(c,s,q):
    history=[dict(r) for r in c.execute('SELECT role,body FROM messages WHERE session=? ORDER BY created DESC,rowid DESC LIMIT 8',(s['id'],)).fetchall()][::-1]
    # User memory deliberately excluded from synthetic-provider contexts.
    memory=[] if s['classification']=='synthetic' else [dict(r) for r in c.execute('SELECT key,value FROM memory WHERE tenant=? AND owner=? ORDER BY updated DESC LIMIT 12',(s['tenant'],s['owner']))]
    search=q
    if len(terms(q))<=3 and history and re.search(r'\b(it|that|this|more|there|they|them|what about)\b',q.lower()):
        prior=next((m['body'] for m in reversed(history) if m['role']=='user' and not m['body'].startswith('/')), '')
        search=prior+' '+q
    evidence=retrieve(c,s['tenant'],search,s['classification'])
    return {'history':history,'memory':memory,'evidence':evidence}
