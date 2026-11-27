from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import get_settings
from app.api.health import router as health_router
from app.api.meta import router as meta_router
from app.api.analytics import router as analytics_router
from app.api.merchants import router as merchants_router
from app.api.transactions import router as transactions_router
from app.api.anomalies import router as anomalies_router
from app.api.incidents import router as incidents_router
from app.api.clusters import router as clusters_router
from app.api.summary import router as summary_router
from app.api.export import router as export_router
from app.api.forecast import router as forecast_router
from app.api.replay import router as replay_router
from app.api.notify import router as notify_router
from app.api.evaluation import router as evaluation_router
from app.api.calendar import router as calendar_router
from app.api.chat import router as chat_router
from app.api.compare import router as compare_router
from app.api.ai_features import router as ai_features_router

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    openapi_url=f"{settings.api_prefix}/openapi.json",
    docs_url=f"{settings.api_prefix}/docs",
    redoc_url=f"{settings.api_prefix}/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router, prefix=settings.api_prefix, tags=["Health"])
app.include_router(meta_router, prefix=settings.api_prefix, tags=["Metadata"])
app.include_router(analytics_router, prefix=settings.api_prefix, tags=["Analytics"])
app.include_router(merchants_router, prefix=settings.api_prefix, tags=["Merchants"])
app.include_router(transactions_router, prefix=settings.api_prefix, tags=["Transactions"])
app.include_router(anomalies_router, prefix=settings.api_prefix, tags=["Anomalies"])
app.include_router(incidents_router, prefix=settings.api_prefix, tags=["Incidents"])
app.include_router(clusters_router, prefix=settings.api_prefix, tags=["Clusters"])
app.include_router(summary_router, prefix=settings.api_prefix, tags=["Summary"])
app.include_router(export_router, prefix=settings.api_prefix, tags=["Export"])
app.include_router(forecast_router, prefix=settings.api_prefix, tags=["Forecast"])
app.include_router(replay_router, prefix=settings.api_prefix, tags=["Replay"])
app.include_router(notify_router, prefix=settings.api_prefix, tags=["Notify"])
app.include_router(evaluation_router, prefix=settings.api_prefix, tags=["Evaluation"])
app.include_router(calendar_router, prefix=settings.api_prefix, tags=["Calendar"])
app.include_router(chat_router, prefix=settings.api_prefix, tags=["Chat"])
app.include_router(compare_router, prefix=settings.api_prefix, tags=["Compare"])
app.include_router(ai_features_router, prefix=settings.api_prefix, tags=["AI Features"])


@app.get("/", include_in_schema=False)
def root_info():
    return {
        "app": settings.app_name,
        "docs": f"{settings.api_prefix}/docs",
        "health": f"{settings.api_prefix}/health",
    }
