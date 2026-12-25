"""Minimal constant-time Bearer authentication for the MCP HTTP endpoint."""
import hmac
from starlette.responses import JSONResponse


class MCPBearerAuthMiddleware:
    """Protect only the MCP HTTP path; leave unrelated ASGI routes untouched."""

    def __init__(self, app, token: str):
        token = token.strip() if isinstance(token, str) else ""
        if len(token) < 32:
            raise ValueError("MCP_API_KEY must contain at least 32 characters")
        self.app = app
        self.expected = ("Bearer " + token).encode("utf-8")

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        if path != "/mcp" and not path.startswith("/mcp/"):
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers", []))
        supplied = headers.get(b"authorization", b"")
        if not hmac.compare_digest(supplied, self.expected):
            response = JSONResponse(
                {"error": "unauthorized", "detail": "A valid MCP Bearer token is required."},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)
