"""The running server's version, for Settings and desktop bundle validation."""

from fastapi import APIRouter

from .... import __desktop_update_channel__, __version__
from ...state import AppState


def router(_state: AppState) -> APIRouter:
    routes = APIRouter()

    async def app_version() -> dict[str, str]:
        return {"version": __version__, "update_channel": __desktop_update_channel__}

    routes.add_api_route("/api/app-version", app_version, methods=["GET"])
    return routes
