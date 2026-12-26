import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import get_settings
from app.db.database import SessionLocal
from app.db.seed import seed_database
from app.mcp_server.server import build_mcp_asgi_app, mcp
from app.routers import auth, chat, commerce
from app.services.order_simulator import order_simulator_loop
def create_app() -> FastAPI:
    settings = get_settings()
    mcp_asgi_app = build_mcp_asgi_app()
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db = SessionLocal()
        try:
            seed_database(db)
        finally:
            db.close()
        sim_task = asyncio.create_task(order_simulator_loop())
        try:
            async with mcp.session_manager.run():
                yield
        finally:
            sim_task.cancel()
    application = FastAPI(title=settings.APP_NAME, lifespan=lifespan)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list + ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.include_router(auth.router)
    application.include_router(commerce.router)
    application.include_router(chat.router)
    @application.get("/health")
    def health():
        return {"status": "ok", "service": "twiggy-genie"}
    # Mount MCP app last so /mcp works directly without 307 trailing-slash redirects
    application.mount("/", mcp_asgi_app)
    return application
app = create_app()