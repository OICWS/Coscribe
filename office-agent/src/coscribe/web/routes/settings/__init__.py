"""Settings routes: one module per resource."""

from __future__ import annotations

from fastapi import APIRouter

from ...state import AppState
from . import (
    activity,
    catalog,
    code,
    config,
    design_systems,
    doctor,
    environments,
    libreoffice,
    memory,
    named_environments,
    providers,
    proxy,
    secrets,
    storage,
    updates,
    version,
)


def router(state: AppState) -> APIRouter:
    router = APIRouter()
    modules = (catalog, config, code, secrets, memory, providers, environments, named_environments)
    for module in (
        *modules,
        activity,
        design_systems,
        doctor,
        libreoffice,
        proxy,
        storage,
        updates,
        version,
    ):
        router.include_router(module.router(state))
    return router
