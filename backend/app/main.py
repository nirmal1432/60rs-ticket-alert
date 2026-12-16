from fastapi import FastAPI
from fastapi.responses import JSONResponse
import logging

logger = logging.getLogger(__name__)
from backend.app.database import get_connection
from backend.app.routes.admin import notifications as admin_notifications
from backend.app.routes.admin import dashboard as admin_dashboard
from backend.app.routes.admin import users as admin_users
from backend.app.routes.admin import theatres as admin_theatres
from backend.app.routes.admin import movies as admin_movies

from backend.app.routes import (
    theatres,
    movies,
    shows,
    subscriptions,
    notifications,
    users,
    devices
)

app = FastAPI(
    title="60rs Ticket Alert API",
    version="1.0.0",
    description="Central ticket availability monitoring platform"
)

app.include_router(theatres.router)
app.include_router(movies.router)
app.include_router(shows.router)
app.include_router(subscriptions.router)
app.include_router(notifications.router)
app.include_router(users.router)


@app.get("/")
def home():
    return {
        "success": True,
        "message": "60rs Ticket Alert API is running"
    }


@app.get("/api/health")
def health():
    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
                cursor.execute("SELECT current_user")
                role = cursor.fetchone()[0] 
                logger.warning("Backend database role: %s", role)

        return {
            "success": True,
            "api": "running",
            "database": "connected"
        }


    except Exception:
        return JSONResponse(
            status_code=503,
            content={
                "success": False,
                "api": "running",
                "database": "disconnected"
            }
        )
app.include_router(devices.router)

app.include_router(admin_notifications.router)

app.include_router(admin_dashboard.router)
app.include_router(admin_users.router)
app.include_router(admin_theatres.router)
app.include_router(admin_movies.router)
