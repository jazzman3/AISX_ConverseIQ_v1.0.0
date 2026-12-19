import json, os
from dataclasses import dataclass
from urllib.parse import urlparse

def https(value):
    u=urlparse(value)
    return u.scheme=='https' and bool(u.hostname) and not u.username and not u.password and not u.fragment

@dataclass
class Settings:
    db: str='data/converseiq.db'
    auth_mode: str='oidc'
    tokens_json: str='{}'
    issuer: str=''
    audience: str=''
    jwks_url: str=''
    integration_tenant: str=''
    llm_url: str=''
    llm_key: str=''
    llm_model: str=''
    input_price: int=2  # microdollars per token; configured ceiling, not a billing quote
    output_price: int=8
    daily_budget: int=5000000
    mcp_url: str=''
    mcp_token: str=''
    def validate(self):
        if self.auth_mode not in ('demo','oidc'): raise ValueError('AUTH_MODE must be demo or oidc')
        if self.auth_mode=='oidc' and not (https(self.issuer) and https(self.jwks_url) and self.audience):
            raise ValueError('OIDC HTTPS issuer, JWKS and audience required')
        if self.llm_url and not (https(self.llm_url) and self.llm_key and self.llm_model and self.integration_tenant):
            raise ValueError('Incomplete LLM config')
        if self.mcp_url and not (https(self.mcp_url) and self.mcp_token and self.integration_tenant):
            raise ValueError('Incomplete MCP config')
        if min(self.input_price,self.output_price,self.daily_budget)<=0: raise ValueError('Positive budgets required')
        return self
    @classmethod
    def env(cls):
        # Environment overrides local .env; no shell evaluation.
        values={}
        if os.path.isfile('.env'):
            for line in open('.env',encoding='utf8'):
                if '=' in line and not line.lstrip().startswith('#'):
                    k,v=line.strip().split('=',1); values[k]=v
        values.update(os.environ)
        s=cls()
        for key in s.__dataclass_fields__:
            val=values.get('CONVERSEIQ_'+key.upper())
            if val is not None: setattr(s,key,int(val) if isinstance(getattr(s,key),int) else val)
        return s.validate()
