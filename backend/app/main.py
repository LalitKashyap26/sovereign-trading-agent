import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from app.api.routes import router
from app.strategies.engine import run_dynamic_signal_cycle
from app.ai_engine.sovereign_model import sovereign_learner

scheduler = AsyncIOScheduler()


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        await run_dynamic_signal_cycle(persist=True)
    except Exception:
        pass
    scheduler.add_job(
        lambda: asyncio.create_task(run_dynamic_signal_cycle(persist=True)),
        "interval",
        seconds=45,
    )
    scheduler.add_job(
        lambda: asyncio.create_task(sovereign_learner.learn_from_stored_signals()),
        "cron",
        hour=15,
        minute=35,
    )
    scheduler.start()
    yield
    scheduler.shutdown()


app = FastAPI(title="Sovereign AI Trading Agent", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router, prefix="/api")