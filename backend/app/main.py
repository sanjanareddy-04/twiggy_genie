from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.auth import router as auth_router
from app.api.commerce import router as commerce_router
from app.api.genie import router as genie_router
from app.config import settings
from app.database import Base, SessionLocal, engine
from app.import_data import import_dataset
from app.mcp_server import mcp, mcp_requested_allergens, mcp_user_id
from app.models import User
from app.security import decode_access_token
from app import models  # noqa: F401

mcp_asgi_app = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        import_dataset(db)
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy + Genie API", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
app.include_router(auth_router)
app.include_router(commerce_router)
app.include_router(genie_router)


@app.middleware("http")
async def authenticate_mcp(request: Request, call_next):
    if request.url.path == "/mcp" or request.url.path.startswith("/mcp/"):
        header = request.headers.get("authorization", "")
        scheme, _, token = header.partition(" ")
        user_id = decode_access_token(token) if scheme.lower() == "bearer" and token else None
        if user_id is None:
            return JSONResponse({"detail": "Valid Bearer authentication is required for MCP"}, status_code=401, headers={"WWW-Authenticate": "Bearer"})
        with SessionLocal() as db:
            if db.get(User, user_id) is None:
                return JSONResponse({"detail": "User not found"}, status_code=401)
        context_token = mcp_user_id.set(user_id)
        allergen_values = frozenset(value.strip().lower() for value in request.headers.get("x-twiggy-allergens", "").split(",") if value.strip())
        allergen_context_token = mcp_requested_allergens.set(allergen_values)
        try:
            return await call_next(request)
        finally:
            mcp_requested_allergens.reset(allergen_context_token)
            mcp_user_id.reset(context_token)
    return await call_next(request)


app.mount("/mcp", mcp_asgi_app)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
