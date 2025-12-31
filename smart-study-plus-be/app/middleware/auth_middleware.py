import os
import requests
from fastapi import Request, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

security = HTTPBearer()

# Supabase credentials from environment variables
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")

# Publicly accessible routes (no authentication required)
PUBLIC_PATHS = {
    "/docs",
    "/redoc",
    "/openapi.json",
    "/api/auth/login",
    "/api/auth/signup",
    "/api/user/session/start",
    "/api/user/session/end",
    "/api/user/create",
    "/api/user/auth-status",
}

async def verify_supabase_token(credentials: HTTPAuthorizationCredentials = Depends(security)):
    """
    Middleware function to verify Supabase JWT tokens from Authorization headers.
    """
    if not credentials:
        raise HTTPException(status_code=403, detail="Invalid authorization credentials")

    token = credentials.credentials

    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {token}"
    }
    response = requests.get(f"{SUPABASE_URL}/auth/v1/user", headers=headers)

    if response.status_code != 200:
        raise HTTPException(status_code=401, detail="Invalid token")

    user_data = response.json()

    if "id" not in user_data:
        raise HTTPException(status_code=401, detail="Invalid token: user ID missing")

    return {
        "user_id": str(user_data["id"]),  
        "email": user_data.get("email", ""),
        "display_name": user_data.get("user_metadata", {}).get("display_name", ""),
    }
class AuthMiddleware(BaseHTTPMiddleware):
    def __init__(self, app):
        super().__init__(app)

    async def dispatch(self, request: Request, call_next):
        """
        Middleware to enforce authentication via Supabase.
        """
        # Handle preflight requests
        if request.method == "OPTIONS":
            return await call_next(request)

        # Allow public paths without authentication
        if any(request.url.path.startswith(path.replace("{test_id}", "")) for path in PUBLIC_PATHS):
            return await call_next(request)

        try:
            auth = request.headers.get("Authorization")
            if not auth:
                raise HTTPException(status_code=401, detail="No authorization token provided")

            scheme, token = auth.split()
            if scheme.lower() != "bearer":
                raise HTTPException(status_code=401, detail="Invalid authentication scheme")

            # Validate with Supabase
            headers = {
                "apikey": SUPABASE_KEY,
                "Authorization": f"Bearer {token}"
            }
            response = requests.get(f"{SUPABASE_URL}/auth/v1/user", headers=headers)

            if response.status_code != 200:
                raise HTTPException(status_code=401, detail="Invalid token")

            user_data = response.json()

            # Attach normalized user data to request
            request.state.user = {
                "user_id": user_data["id"],  
                "email": user_data.get("email", ""),
                "display_name": user_data.get("user_metadata", {}).get("display_name", ""),
            }

        except HTTPException as e:
            return JSONResponse(status_code=e.status_code, content={"detail": e.detail})
        except Exception as e:
            return JSONResponse(status_code=500, content={"detail": "Internal Server Error"})

        return await call_next(request)