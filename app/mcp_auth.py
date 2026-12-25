"""OAuth 2.1 JWT resource-server authentication for the MCP endpoint."""
import asyncio
import os
import time
from urllib.parse import urlsplit
import httpx
import jwt
from pydantic import AnyHttpUrl
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings

class JWKSJWTTokenVerifier(TokenVerifier):
    """Validate RS256 access tokens using an authorization server's JWKS."""
    def __init__(self, *, issuer, audience, jwks_url, resource_url, required_scopes,
                 cache_seconds=300, timeout_seconds=5.0):
        self.issuer=issuer
        self.audience=audience
        self.jwks_url=jwks_url
        self.resource_url=resource_url
        self.required_scopes=set(required_scopes)
        self.cache_seconds=max(30,cache_seconds)
        self.timeout_seconds=timeout_seconds
        self._jwks=None
        self._jwks_expires_at=0.0
        self._jwks_lock=asyncio.Lock()

    async def _get_jwks(self):
        if self._jwks is not None and time.monotonic()<self._jwks_expires_at:
            return self._jwks
        async with self._jwks_lock:
            if self._jwks is not None and time.monotonic()<self._jwks_expires_at:
                return self._jwks
            async with httpx.AsyncClient(timeout=self.timeout_seconds,follow_redirects=False) as client:
                response=await client.get(self.jwks_url)
                response.raise_for_status()
                payload=response.json()
            if not isinstance(payload,dict) or not isinstance(payload.get("keys"),list):
                raise ValueError("Invalid JWKS response")
            self._jwks=payload
            self._jwks_expires_at=time.monotonic()+self.cache_seconds
            return payload

    async def verify_token(self,token):
        if not token or len(token)>16384:
            return None
        try:
            header=jwt.get_unverified_header(token)
            if header.get("alg")!="RS256" or not header.get("kid"):
                return None
            jwks=await self._get_jwks()
            matching=[item for item in jwks["keys"]
                if item.get("kid")==header["kid"] and item.get("kty")=="RSA"
                and item.get("use","sig")=="sig"]
            if len(matching)!=1:
                return None
            key=jwt.PyJWK.from_dict(matching[0],algorithm="RS256").key
            claims=jwt.decode(token,key,algorithms=["RS256"],issuer=self.issuer,
                audience=self.audience,options={"require":["exp","iss","aud"]},leeway=30)
            # Auth0 RBAC access tokens may expose granted permissions in
            # the "permissions" array instead of an OAuth "scope" string.
            scopes=[]
            for raw in (claims.get("scope"),claims.get("scp"),claims.get("permissions")):
                if raw is None:
                    continue
                if isinstance(raw,str):
                    scopes.extend(raw.split())
                elif isinstance(raw,list) and all(isinstance(x,str) for x in raw):
                    scopes.extend(raw)
                else:
                    return None
            scopes=list(dict.fromkeys(scopes))
            if not self.required_scopes.issubset(set(scopes)):
                return None
            audiences=claims.get("aud",[])
            if isinstance(audiences,str):
                audiences=[audiences]
            resource_claim=claims.get("resource")
            if self.resource_url not in audiences and resource_claim != self.resource_url:
                return None
            client_id=claims.get("client_id") or claims.get("azp") or claims.get("appid") or "unknown-client"
            return AccessToken(token=token,client_id=str(client_id),scopes=scopes,
                expires_at=int(claims["exp"]),resource=self.resource_url,
                subject=claims.get("sub"),claims=claims)
        except (jwt.PyJWTError,httpx.HTTPError,ValueError,TypeError,KeyError):
            return None

def build_mcp_oauth_config(environ=None):
    """Build the MCP SDK OAuth resource-server configuration from environment variables."""
    env=os.environ if environ is None else environ
    names=("MCP_OAUTH_ISSUER_URL","MCP_OAUTH_AUDIENCE","MCP_OAUTH_JWKS_URL","MCP_OAUTH_RESOURCE_URL")
    values={name:str(env.get(name,"")).strip() for name in names}
    if not any(values.values()):
        return None,None
    missing=[name for name,value in values.items() if not value]
    if missing:
        raise ValueError("Incomplete MCP OAuth configuration; missing: "+", ".join(missing))
    for name in ("MCP_OAUTH_ISSUER_URL","MCP_OAUTH_JWKS_URL","MCP_OAUTH_RESOURCE_URL"):
        parsed=urlsplit(values[name])
        if parsed.scheme!="https" and parsed.hostname not in ("localhost","127.0.0.1","::1"):
            raise ValueError(name+" must use HTTPS outside localhost")
    resource_url=values["MCP_OAUTH_RESOURCE_URL"].rstrip("/")
    if not resource_url.endswith("/mcp"):
        raise ValueError("MCP_OAUTH_RESOURCE_URL must end in /mcp")
    scopes=[item for item in str(env.get("MCP_OAUTH_REQUIRED_SCOPES","mcp:access")).split() if item]
    if not scopes:
        raise ValueError("MCP_OAUTH_REQUIRED_SCOPES must contain at least one scope")
    verifier=JWKSJWTTokenVerifier(issuer=values["MCP_OAUTH_ISSUER_URL"],
        audience=values["MCP_OAUTH_AUDIENCE"],jwks_url=values["MCP_OAUTH_JWKS_URL"],
        resource_url=resource_url,required_scopes=scopes)
    settings=AuthSettings(issuer_url=AnyHttpUrl(values["MCP_OAUTH_ISSUER_URL"]),
        resource_server_url=AnyHttpUrl(resource_url),required_scopes=scopes,
        validate_token_resource=False)
    return verifier,settings
