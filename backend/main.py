import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from fastapi.responses import JSONResponse

from backend import security
from backend.api import rest, ws_call
from backend.config import get_settings
from backend.db.seed import seed_db
from backend.db.session import get_engine
from backend.logging_config import setup_logging
from backend.voice.factory import voice_mode

log = logging.getLogger("hellodesk")


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    settings = get_settings()
    business_id = seed_db()  # idempotent: creates tables and the demo clinic if missing
    log.info("backend started", extra={"business_id": business_id, "mock_voice": settings.mock_voice,
                                       "mock_llm": settings.mock_llm})
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="Hellodesk backend", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )

    @app.middleware("http")
    async def access_log(request: Request, call_next):
        started = time.perf_counter()
        if request.url.path.startswith("/api") and request.method != "OPTIONS":
            ip = security.client_ip(request.client, request.headers)
            write = request.method in ("POST", "PUT", "PATCH", "DELETE")
            current = get_settings()  # read per request so limits can be changed without rebuilding the app
            limiter, limit = (security.rest_writes, current.rate_limit_write_per_minute) if write else (security.rest_reads, current.rate_limit_per_minute)
            wait = limiter.hit(ip, limit, 60)
            if wait is not None:
                return JSONResponse({"detail": "Too many requests. Slow down and try again shortly."}, status_code=429,
                                    headers={"Retry-After": str(int(wait) + 1), **security.SECURITY_HEADERS})
        response = await call_next(request)
        for name, value in security.SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        log.info("request", extra={"method": request.method, "path": request.url.path, "status": response.status_code,
                                   "ms": round((time.perf_counter() - started) * 1000)})
        return response

    app.include_router(ws_call.router)
    app.include_router(rest.router)

    @app.get("/health")
    def health():
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ok", "mock_voice": settings.mock_voice, "mock_llm": settings.mock_llm,
                "classifier": settings.classifier, "voice_mode": voice_mode()}

    return app


app = create_app()
