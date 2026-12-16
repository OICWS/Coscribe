"""One conversation: the session that runs a thread's turns, approvals and
history, and the small stores it reads. Used by the web server and the CLI,
which is why it does not live under web/ and knows nothing of HTTP: it talks to
whoever is connected through an EventSink."""

from .activity import OPENABLE_EXTENSIONS, open_in_os
from .approvals import question_answer
from .artifact_files import ArtifactFileError, copy_file, rename_file, trash_file
from .artifacts import ArtifactRegistry, adopt_thread, describe_artifact
from .board_edits import (
    BoardEditError,
    BoardElementChanged,
    board_edit_file,
    edit_board_element,
    plan_board_edit,
    remember_board_edit,
)
from .board_undo import (
    NothingToUndo,
    PageWrittenSince,
    intend_undo,
    keep_for_undo,
    redo_board_edit,
    steps_left,
    undo_board_edit,
)
from .chat_files import ChatFiles
from .connector_offer import OfferLog, connected_note
from .dashboard import DashboardDataError, is_dashboard, read_dashboard_data, render_dashboard
from .design_canvas import (
    CanvasError,
    canvas_folder,
    in_scheme,
    is_canvas,
    place_on_canvas,
    read_canvas,
    variables_style,
)
from .folder_access import add_allowed_folder, join_library
from .page_shot import NoBrowser, PageShotError, find_browser
from .page_tools import NotSquare, export_board, served_page
from .session import ChatSessionLG
from .thread_meta import ThreadMetaStore
from .turn_export import eval_candidate, failed_turns, find_turn
from .workspace_folder import WorkspaceFolders
from .workspace_permissions import WorkspacePermissions

__all__ = [
    "OPENABLE_EXTENSIONS",
    "ChatSessionLG",
    "ThreadMetaStore",
    "question_answer",
    "OfferLog",
    "connected_note",
    "ArtifactFileError",
    "ArtifactRegistry",
    "adopt_thread",
    "copy_file",
    "rename_file",
    "trash_file",
    "describe_artifact",
    "ChatFiles",
    "BoardEditError",
    "BoardElementChanged",
    "NothingToUndo",
    "PageWrittenSince",
    "intend_undo",
    "keep_for_undo",
    "undo_board_edit",
    "redo_board_edit",
    "steps_left",
    "board_edit_file",
    "edit_board_element",
    "plan_board_edit",
    "remember_board_edit",
    "CanvasError",
    "canvas_folder",
    "in_scheme",
    "is_canvas",
    "place_on_canvas",
    "read_canvas",
    "variables_style",
    "served_page",
    "export_board",
    "PageShotError",
    "NoBrowser",
    "find_browser",
    "NotSquare",
    "DashboardDataError",
    "is_dashboard",
    "read_dashboard_data",
    "render_dashboard",
    "open_in_os",
    "failed_turns",
    "find_turn",
    "eval_candidate",
    "WorkspaceFolders",
    "add_allowed_folder",
    "join_library",
    "WorkspacePermissions",
]
