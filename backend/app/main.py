"""FastAPI application entry point for OrderRescue."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routes import router as api_router
from app.simulate import router as simulate_router
from app.webhook import router as webhook_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: could start APScheduler here (stage 2)
    yield
    # Shutdown: clean up


app = FastAPI(
    title="OrderRescue",
    description="AI agent that watches orders, spots problems, and resolves them with human approval.",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS for the Next.js frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:3001",
        "https://orderrescue-ashen.vercel.app",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount routers
app.include_router(api_router, prefix="/api")
app.include_router(webhook_router, prefix="/api")
app.include_router(simulate_router, prefix="/api")


@app.get("/health")
async def health():
    return {"status": "ok", "service": "orderrescue"}
