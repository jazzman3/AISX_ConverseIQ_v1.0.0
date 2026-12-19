import json,secrets,sys,os
from .config import Settings
from .db import DB,uid,now
def credentials():
    if os.path.exists('.env'): raise SystemExit('.env already exists; refusing overwrite')
    tokens={secrets.token_urlsafe(32):{'tenant_id':'aisx-demo','sub':r,'role':r} for r in ['operator','admin','reviewer','viewer']}
    fd=os.open('.env',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as f: f.write('CONVERSEIQ_AUTH_MODE=demo\nCONVERSEIQ_TOKENS_JSON='+json.dumps(tokens,separators=(',',':'))+'\nCONVERSEIQ_INTEGRATION_TENANT=aisx-demo\n')
    for k,v in tokens.items(): print(v['role']+': '+k)
def seed():
    s=Settings.env()
    if s.auth_mode!='demo': raise SystemExit('Seed allowed only in demo mode')
    db=DB(s.db)
    with db.connect(True) as c:
        for title,body in [
            ('IT support playbook','For password reset, open a support request through the help desk. Never share passwords. Standard tickets receive an initial response within four business hours.'),
            ('Remote work policy','Employees may request remote work through their manager. Use approved VPN and multifactor authentication when accessing company systems.'),
            ('AI assistant governance','External AI tools require an independent review and approved synthetic data. Do not enter confidential client information. Human reviewers must validate high-impact decisions.'),
            ('Travel and expense policy','Submit travel receipts within 30 days. Manager approval is required before booking international travel. Reimbursements are reviewed by Finance.')]:
            if not c.execute('SELECT 1 FROM documents WHERE tenant=? AND title=?',('aisx-demo',title)).fetchone():
                c.execute('INSERT INTO documents VALUES(?,?,?,?,?,?,?)',(uid(),'aisx-demo',title,body,'synthetic',1,now()))
    print('Synthetic knowledge seeded for aisx-demo')
if __name__=='__main__':
    if len(sys.argv)!=2 or sys.argv[1] not in ('credentials','seed'): raise SystemExit('Usage: python -m converseiq.demo credentials|seed')
    globals()[sys.argv[1]]()
