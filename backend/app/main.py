import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .errors import install_error_handlers
from .logging_config import configure_logging, request_id_var
from .routers import auth, projects

settings = get_settings()
settings.validate_for_runtime()
configure_logging(settings.log_level)
logger = logging.getLogger("archvista.api")

app = FastAPI(title="ArchVista API", version="0.12.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-IR-Version"],
)
install_error_handlers(app)


@app.middleware("http")
async def request_context(request: Request, call_next):
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
    token = request_id_var.set(rid)
    try:
        response = await call_next(request)
    finally:
        request_id_var.reset(token)
    response.headers["X-Request-ID"] = rid
    return response


@app.get("/health", tags=["system"])
def health():
    return {"status": "ok", "version": app.version}


app.include_router(auth.router)
app.include_router(projects.router)
