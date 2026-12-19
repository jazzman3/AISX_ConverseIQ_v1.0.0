import sys
from . import demo,worker
if __name__=='__main__':
    if len(sys.argv)!=2: raise SystemExit('Usage: python -m converseiq.launch api|worker|seed')
    if sys.argv[1]=='api':
        import uvicorn
        uvicorn.run('converseiq.app:create_app',factory=True,host='127.0.0.1',port=8000,access_log=False)
    elif sys.argv[1]=='worker': worker.main()
    elif sys.argv[1]=='seed': demo.seed()
    else: raise SystemExit('Unknown command')
