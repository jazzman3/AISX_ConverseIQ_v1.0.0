import asyncio,sys,time,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import jwt,httpx
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from converseiq.config import Settings
from converseiq.security import Auth
from converseiq.provider import call_llm
class Integrations(unittest.TestCase):
    def test_oidc_signature_and_claims(self):
        s=Settings(issuer='https://id.example',audience='converseiq',jwks_url='https://id.example/jwks')
        auth=Auth(s);key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        c={'iss':s.issuer,'aud':s.audience,'sub':'operator','tenant_id':'A','role':'operator','iat':int(time.time()),'exp':int(time.time())+30}
        with patch.object(auth.keys,'get_signing_key_from_jwt',return_value=SimpleNamespace(key=key.public_key())):
            self.assertEqual(auth.verify(jwt.encode(c,key,algorithm='RS256')).tenant,'A')
            for invalid in [{'aud':'other'},{'iss':'https://other.example'},{'exp':0},{'role':'superadmin'}]:
                with self.assertRaises(HTTPException):auth.verify(jwt.encode({**c,**invalid},key,algorithm='RS256'))
    def test_mcp_stdio(self):
        from mcp import ClientSession,StdioServerParameters
        from mcp.client.stdio import stdio_client
        async def run():
            params=StdioServerParameters(command=sys.executable,args=[str(Path('examples/mcp_demo_server.py').resolve())])
            async with stdio_client(params) as (r,w):
                async with ClientSession(r,w) as session:
                    await session.initialize()
                    self.assertEqual([x.name for x in (await session.list_tools()).tools],['lookup_knowledge'])
                    x=await session.call_tool('lookup_knowledge',{'query':'support'})
                    self.assertFalse(x.isError);self.assertIn('fixture:helpdesk',str(x.content))
        asyncio.run(asyncio.wait_for(run(),15))
    def test_model_http(self):
        s=Settings(llm_url='https://provider.example/chat',llm_key='fixture',llm_model='fixture')
        data={'choices':[{'message':{'content':'Draft'}}],'usage':{'prompt_tokens':25,'completion_tokens':10}}
        transport=httpx.MockTransport(lambda req:httpx.Response(200,json=data))
        real=httpx.Client
        with patch('converseiq.provider.httpx.Client',side_effect=lambda **kw:real(transport=transport,**kw)):
            self.assertEqual(call_llm(s,[{'role':'user','content':'test'}],512),('Draft',25,10))
    def test_provider_oversize(self):
        s=Settings(llm_url='https://provider.example/chat',llm_key='fixture',llm_model='fixture')
        transport=httpx.MockTransport(lambda req:httpx.Response(200,content=b'x'*300000))
        real=httpx.Client
        with patch('converseiq.provider.httpx.Client',side_effect=lambda **kw:real(transport=transport,**kw)):
            with self.assertRaises(ValueError):call_llm(s,[],512)
