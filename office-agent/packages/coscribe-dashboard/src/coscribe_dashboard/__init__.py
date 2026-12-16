"""Read a Dashboard folder and render its page without the app or a network connection."""

from ._page import (
    MAX_DATA_BYTES,
    DashboardDataError,
    dashboard_folder,
    is_dashboard,
    read_dashboard_data,
    render_dashboard,
)

__all__ = [
    "MAX_DATA_BYTES",
    "DashboardDataError",
    "dashboard_folder",
    "is_dashboard",
    "read_dashboard_data",
    "render_dashboard",
]
