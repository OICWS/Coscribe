"""The name a person reads for each built-in tool, kept apart from the id the model calls.

Providers cache the tool list, and saved workflows, approval rules and plugins name tools by
their id (`read_pdf`). The title ("ReadPdf") is what the workflow editor,
the task panel and the permission pages show (`/api/tools`, and the UI's generated copy), and
what a tool exported to another agent carries as its MCP `title`, so the app and a plugin built
on the same engine name a tool alike.

A title is one PascalCase word in the style of Claude Code's tools: a verb, then the object
where it tells two tools apart. Where a tool does what one of Claude Code's does, it takes that
name (Read, Edit, MultiEdit, Glob, Grep, WebSearch, WebFetch, AskUserQuestion, TaskCreate,
ToolSearch), so a person who knows one agent recognises the other. Word, Excel and PowerPoint
files are a "Document", a "Spreadsheet" and a "Presentation".

Ids are being moved to these names too (decision 0063). An old id stays in `RENAMED` for good,
and everything that reads a stored name (a saved workflow, a `settings.json` rule, a
checkpointed conversation, a recorded eval) asks `current_tool_name` first.
"""

from __future__ import annotations

import re
from typing import Any

TOOL_TITLES: dict[str, str] = {
    # Files and folders
    "Glob": "Glob",
    "Grep": "Grep",
    "Read": "Read",
    "Write": "Write",
    "Edit": "Edit",
    "MultiEdit": "MultiEdit",
    "CopyFile": "CopyFile",
    "MoveFile": "MoveFile",
    "DeleteFile": "DeleteFile",
    "FileInfo": "FileInfo",
    "ConvertFile": "ConvertFile",
    "RequestFolderAccess": "RequestFolderAccess",
    "ListArtifacts": "ListArtifacts",
    # Word
    "WriteDocument": "WriteDocument",
    "InsertDocumentText": "InsertDocumentText",
    "ReplaceDocumentText": "ReplaceDocumentText",
    "DeleteDocumentText": "DeleteDocumentText",
    "EditDocumentStructure": "EditDocumentStructure",
    "AddDocumentChart": "AddDocumentChart",
    "AddDocumentImage": "AddDocumentImage",
    "EmbedDocumentFile": "EmbedDocumentFile",
    "InsertWordDesign": "InsertWordDesign",
    "ReadDocumentReview": "ReadDocumentReview",
    "EditDocumentReview": "EditDocumentReview",
    "AcceptTrackedChanges": "AcceptTrackedChanges",
    "RejectTrackedChanges": "RejectTrackedChanges",
    # Excel
    "ShowSpreadsheetChart": "ShowSpreadsheetChart",
    "ShowInteractiveVisual": "ShowInteractiveVisual",
    "WriteCells": "WriteCells",
    "EditSpreadsheet": "EditSpreadsheet",
    "RecalculateSpreadsheet": "RecalculateSpreadsheet",
    # PDF
    "WritePdf": "WritePdf",
    "EditPdf": "EditPdf",
    # PowerPoint
    "WritePresentation": "WritePresentation",
    "BuildPresentation": "BuildPresentation",
    "PreviewSlides": "PreviewSlides",
    "ReadPresentationDesign": "ReadPresentationDesign",
    "ReadThemeColors": "ReadThemeColors",
    "EditThemeColors": "EditThemeColors",
    "ReadSlideXml": "ReadSlideXml",
    "EditSlideXml": "EditSlideXml",
    "ExtractTemplate": "ExtractTemplate",
    "FillTemplate": "FillTemplate",
    "DuplicateSlide": "DuplicateSlide",
    "MoveSlide": "MoveSlide",
    "DeleteSlide": "DeleteSlide",
    "SetSpeakerNotes": "SetSpeakerNotes",
    "SetTransition": "SetTransition",
    "SetSlideBackground": "SetSlideBackground",
    "ListShapes": "ListShapes",
    "ListSlideOptions": "ListSlideOptions",
    "AddShape": "AddShape",
    "EditShape": "EditShape",
    "DeleteShape": "DeleteShape",
    "AddShapeEffect": "AddShapeEffect",
    "CopyShapeFormat": "CopyShapeFormat",
    "EditSlideText": "EditSlideText",
    "EditTableCell": "EditTableCell",
    "EditTableCells": "EditTableCells",
    "MergeTableCells": "MergeTableCells",
    "AddSlideChart": "AddSlideChart",
    "AddFormula": "AddFormula",
    "AddLink": "AddLink",
    "AddSlideImage": "AddSlideImage",
    "ReplaceImage": "ReplaceImage",
    "CropImage": "CropImage",
    "AddTextBackdrop": "AddTextBackdrop",
    "AddIcon": "AddIcon",
    "RecolorIcon": "RecolorIcon",
    "AddAudio": "AddAudio",
    "AddVideo": "AddVideo",
    "AddAnimation": "AddAnimation",
    "MeasurePicture": "MeasurePicture",
    "SaveDesignSystem": "SaveDesignSystem",
    # Looking and checking
    "ViewImage": "ViewImage",
    "ViewPage": "ViewPage",
    "CheckDocument": "CheckDocument",
    "CompareDocuments": "CompareDocuments",
    "ReviewWork": "ReviewWork",
    "SendUserFile": "SendUserFile",
    "PushNotification": "PushNotification",
    "Monitor": "Monitor",
    # Web and images
    "WebSearch": "WebSearch",
    "WebFetch": "WebFetch",
    "HttpRequest": "HttpRequest",
    "SearchImages": "SearchImages",
    "SearchLicensedImages": "SearchLicensedImages",
    "DownloadImage": "DownloadImage",
    # The app's browser (registered only where the desktop app's browser is reachable)
    "OpenPage": "OpenPage",
    "GoBack": "GoBack",
    "ReadPage": "ReadPage",
    "ReadPageText": "ReadPageText",
    "Screenshot": "Screenshot",
    "Hover": "Hover",
    "Scroll": "Scroll",
    "WaitForPage": "WaitForPage",
    "Tabs": "Tabs",
    "Copy": "Copy",
    "Paste": "Paste",
    "Click": "Click",
    "ClickAt": "ClickAt",
    "Type": "Type",
    "PressKey": "PressKey",
    "FillForm": "FillForm",
    "SelectOption": "SelectOption",
    "PageSteps": "PageSteps",
    "Drag": "Drag",
    "AnswerDialog": "AnswerDialog",
    "UploadFile": "UploadFile",
    "SaveTable": "SaveTable",
    "SavePageAsPdf": "SavePageAsPdf",
    "RunPageScript": "RunPageScript",
    # Scripts and background work
    "RunPython": "RunPython",
    "RunNode": "RunNode",
    "RunScriptInBackground": "RunScriptInBackground",
    "RunCommandInBackground": "RunCommandInBackground",
    "ListBackgroundTasks": "ListBackgroundTasks",
    "CheckBackgroundTask": "CheckBackgroundTask",
    "InstallPackage": "InstallPackage",
    "DelegateToCode": "DelegateToCode",
    # Sub-agents
    "Agent": "Agent",
    "CheckAgent": "CheckAgent",
    "ListAgents": "ListAgents",
    "TaskStop": "TaskStop",
    # Waiting and waking
    "Wait": "Wait",
    "WaitUntil": "WaitUntil",
    "WaitForEvent": "WaitForEvent",
    "SignalEvent": "SignalEvent",
    "ListWakeUps": "ListWakeUps",
    "CancelWakeUp": "CancelWakeUp",
    # Conversation and planning
    "AskUserQuestion": "AskUserQuestion",
    "AnswerQuestion": "AnswerQuestion",
    "EnterPlanMode": "EnterPlanMode",
    "ExitPlanMode": "ExitPlanMode",
    "TaskCreate": "TaskCreate",
    "TaskUpdate": "TaskUpdate",
    "TaskList": "TaskList",
    "Remember": "Remember",
    "React": "React",
    "ListConversations": "ListConversations",
    "ReadConversation": "ReadConversation",
    "SendToConversation": "SendToConversation",
    # Skills, tools and connectors
    "Skill": "Skill",
    "ReadSkillFile": "ReadSkillFile",
    "ToolSearch": "ToolSearch",
    "UseTool": "UseTool",
    "FindConnector": "FindConnector",
    "OfferConnector": "OfferConnector",
    "WaitForMcpServers": "WaitForMcpServers",
    "SaveConnectorFile": "SaveConnectorFile",
    "ListSecrets": "ListSecrets",
    # Scheduled tasks and workflows
    "ListScheduledTasks": "ListScheduledTasks",
    "CreateScheduledTask": "CreateScheduledTask",
    "EditScheduledTask": "EditScheduledTask",
    "PauseScheduledTask": "PauseScheduledTask",
    "ResumeScheduledTask": "ResumeScheduledTask",
    "DeleteScheduledTask": "DeleteScheduledTask",
    "UpdateTaskNotes": "UpdateTaskNotes",
    "DraftWorkflow": "DraftWorkflow",
    "ReviseWorkflow": "ReviseWorkflow",
    "TestWorkflow": "TestWorkflow",
}

# Old id -> the id the tool has now. An entry is never removed: a name stored before the rename
# still has to reach the tool.
RENAMED: dict[str, str] = {
    "list_files": "Glob",
    "search_files": "Grep",
    "read_file": "Read",
    "write_file": "Write",
    "edit_file": "Edit",
    "edit_file_batch": "MultiEdit",
    "copy_file": "CopyFile",
    "move_file": "MoveFile",
    "delete_file": "DeleteFile",
    "get_file_info": "FileInfo",
    "read_docx": "ReadDocument",
    "write_docx": "WriteDocument",
    "insert_docx_text": "InsertDocumentText",
    "replace_docx_text": "ReplaceDocumentText",
    "delete_docx_text": "DeleteDocumentText",
    "edit_docx_structure": "EditDocumentStructure",
    "add_docx_chart": "AddDocumentChart",
    "add_docx_image": "AddDocumentImage",
    "embed_docx_file": "EmbedDocumentFile",
    "read_docx_review": "ReadDocumentReview",
    "edit_docx_review": "EditDocumentReview",
    "accept_docx_tracked_changes": "AcceptTrackedChanges",
    "reject_docx_tracked_changes": "RejectTrackedChanges",
    "read_xlsx": "ReadSpreadsheet",
    "write_xlsx_cells": "WriteCells",
    "modify_xlsx": "EditSpreadsheet",
    "recalc_xlsx": "RecalculateSpreadsheet",
    "read_pptx": "ReadPresentation",
    "write_pptx": "WritePresentation",
    "build_pptx_from_pages": "BuildPresentation",
    "render_pptx_preview": "PreviewSlides",
    "check_pptx_delivery": "CheckDocument",
    "read_pptx_design": "ReadPresentationDesign",
    "read_pptx_theme_colors": "ReadThemeColors",
    "edit_pptx_theme_colors": "EditThemeColors",
    "read_pptx_xml": "ReadSlideXml",
    "edit_pptx_xml": "EditSlideXml",
    "extract_pptx_template": "ExtractTemplate",
    "fill_pptx_template": "FillTemplate",
    "duplicate_pptx_slide": "DuplicateSlide",
    "reorder_pptx_slide": "MoveSlide",
    "delete_pptx_slide": "DeleteSlide",
    "set_pptx_notes": "SetSpeakerNotes",
    "set_pptx_transition": "SetTransition",
    "set_pptx_background_image": "SetSlideBackground",
    "list_pptx_transition_types": "ListSlideOptions",
    "list_pptx_shapes": "ListShapes",
    "list_pptx_shape_types": "ListSlideOptions",
    "add_pptx_shape": "AddShape",
    "edit_pptx_shape": "EditShape",
    "delete_pptx_shape": "DeleteShape",
    "add_pptx_shape_effect": "AddShapeEffect",
    "match_pptx_shape_format": "CopyShapeFormat",
    "edit_pptx_text": "EditSlideText",
    "edit_pptx_table_cell": "EditTableCell",
    "edit_pptx_table_cells": "EditTableCells",
    "merge_pptx_table_cells": "MergeTableCells",
    "add_pptx_chart": "AddSlideChart",
    "add_pptx_formula": "AddFormula",
    "add_pptx_hyperlink": "AddLink",
    "add_pptx_image": "AddSlideImage",
    "replace_pptx_image": "ReplaceImage",
    "crop_pptx_image": "CropImage",
    "add_pptx_scrim": "AddTextBackdrop",
    "add_pptx_icon": "AddIcon",
    "list_pptx_icons": "ListSlideOptions",
    "recolor_pptx_icon": "RecolorIcon",
    "add_pptx_audio": "AddAudio",
    "add_pptx_video": "AddVideo",
    "add_pptx_animation": "AddAnimation",
    "list_pptx_animation_types": "ListSlideOptions",
    "read_pdf": "ReadPdf",
    "search_pdf": "Grep",
    # Merged into Grep (#1207 step 4).
    "SearchPdf": "Grep",
    "write_pdf": "WritePdf",
    "modify_pdf": "EditPdf",
    "search_documents": "Grep",
    "SearchDocuments": "Grep",
    # Merged into Agent and ListSlideOptions (#1207 step 6); IMPLIED_ARGUMENTS keeps their meaning.
    "BackgroundAgent": "Agent",
    "ListShapeTypes": "ListSlideOptions",
    "ListIcons": "ListSlideOptions",
    "ListTransitions": "ListSlideOptions",
    "ListAnimations": "ListSlideOptions",
    # TaskStop does what each of these did; a stored name still has to reach it.
    "StopAgent": "TaskStop",
    "StopBackgroundTask": "TaskStop",
    # CheckDocument checks a deck as CheckPresentation did, and every other office file.
    "CheckPresentation": "CheckDocument",
    # Folded into Read (#1207 step 5).
    "ReadDocument": "Read",
    "ReadSpreadsheet": "Read",
    "ReadPresentation": "Read",
    "ReadPdf": "Read",
    "convert_office_file": "ConvertFile",
    "browser_navigate": "OpenPage",
    "browser_navigate_back": "GoBack",
    "browser_snapshot": "ReadPage",
    "browser_read_text": "ReadPageText",
    "browser_screenshot": "Screenshot",
    "browser_hover": "Hover",
    "browser_scroll": "Scroll",
    "browser_wait_for": "WaitForPage",
    "browser_tabs": "Tabs",
    "browser_copy": "Copy",
    "browser_paste": "Paste",
    "browser_click": "Click",
    "browser_click_at": "ClickAt",
    "browser_type": "Type",
    "browser_press_key": "PressKey",
    "browser_fill_form": "FillForm",
    "browser_select_option": "SelectOption",
    "browser_steps": "PageSteps",
    "browser_drag": "Drag",
    "browser_handle_dialog": "AnswerDialog",
    "browser_file_upload": "UploadFile",
    "browser_save_table": "SaveTable",
    "browser_save_pdf": "SavePageAsPdf",
    "browser_evaluate": "RunPageScript",
    "web_search": "WebSearch",
    "read_web_page": "WebFetch",
    "http_request": "HttpRequest",
    "list_secrets": "ListSecrets",
    "search_images": "SearchImages",
    "search_licensed_images": "SearchLicensedImages",
    "download_image": "DownloadImage",
    "look_at_image": "ViewImage",
    "look_at_page": "ViewPage",
    "measure_picture": "MeasurePicture",
    "save_design_system": "SaveDesignSystem",
    "request_folder_access": "RequestFolderAccess",
    "list_artifacts": "ListArtifacts",
    "run_python_script": "RunPython",
    "run_node_script": "RunNode",
    "run_background_script": "RunScriptInBackground",
    "run_background_command": "RunCommandInBackground",
    "list_background_tasks": "ListBackgroundTasks",
    "check_background_task": "CheckBackgroundTask",
    "kill_background_task": "TaskStop",
    "install_package": "InstallPackage",
    "run_code_task": "DelegateToCode",
    "spawn_agent": "Agent",
    "spawn_agent_background": "Agent",
    "check_subagent_task": "CheckAgent",
    "list_subagent_tasks": "ListAgents",
    "stop_subagent": "TaskStop",
    "review_work": "ReviewWork",
    "sleep_for": "Wait",
    "sleep_until": "WaitUntil",
    "wake_on_event": "WaitForEvent",
    "signal_event": "SignalEvent",
    "list_wakes": "ListWakeUps",
    "cancel_wake": "CancelWakeUp",
    "ask_user_question": "AskUserQuestion",
    "answer_question_card": "AnswerQuestion",
    "exit_plan_mode": "ExitPlanMode",
    "task_create": "TaskCreate",
    "task_update": "TaskUpdate",
    "task_list": "TaskList",
    "remember": "Remember",
    "react_to_message": "React",
    "list_conversations": "ListConversations",
    "read_conversation": "ReadConversation",
    "send_to_conversation": "SendToConversation",
    "load_skill": "Skill",
    "read_skill_file": "ReadSkillFile",
    "search_tools": "ToolSearch",
    "use_tool": "UseTool",
    "find_connector": "FindConnector",
    "offer_connector": "OfferConnector",
    "save_connector_file": "SaveConnectorFile",
    "list_scheduled_tasks": "ListScheduledTasks",
    "create_scheduled_task": "CreateScheduledTask",
    "edit_scheduled_task": "EditScheduledTask",
    "pause_scheduled_task": "PauseScheduledTask",
    "resume_scheduled_task": "ResumeScheduledTask",
    "delete_scheduled_task": "DeleteScheduledTask",
    "update_task_notes": "UpdateTaskNotes",
    "draft_workflow": "DraftWorkflow",
    "revise_workflow": "ReviseWorkflow",
    "test_workflow": "TestWorkflow",
}


def current_tool_name(name: str) -> str:
    """The id `name` stands for now; any id that was never renamed comes back as it is."""
    seen: set[str] = set()
    while name in RENAMED and name not in seen:
        seen.add(name)
        name = RENAMED[name]
    return name


# What an old id meant beyond its name once its tool was merged into one that takes an argument
# for it: without these, a call by the old id would run the merged tool's default instead.
IMPLIED_ARGUMENTS: dict[str, dict[str, Any]] = {
    "BackgroundAgent": {"run_in_background": True},
    "spawn_agent_background": {"run_in_background": True},
    "ListShapeTypes": {"kind": "shapes"},
    "list_pptx_shape_types": {"kind": "shapes"},
    "ListIcons": {"kind": "icons"},
    "list_pptx_icons": {"kind": "icons"},
    "ListTransitions": {"kind": "transitions"},
    "list_pptx_transition_types": {"kind": "transitions"},
    "ListAnimations": {"kind": "animations"},
    "list_pptx_animation_types": {"kind": "animations"},
}


def current_tool_call(name: str, args: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """The id and arguments a call made by `name` stands for now (`current_tool_name`, plus
    what an old id implied)."""
    implied = IMPLIED_ARGUMENTS.get(name)
    return current_tool_name(name), {**args, **implied} if implied else args


def former_tool_names(name: str) -> list[str]:
    """Every id that now stands for `name`, so a pattern written against an old id still
    matches the tool."""
    return [old for old in RENAMED if old != name and current_tool_name(old) == name]


def former_names_of_call(name: str, args: dict[str, Any]) -> list[str]:
    """The old ids a call to `name` with `args` could have been made by: an id whose implied
    arguments the call does not carry stood for a narrower tool (a rule against BackgroundAgent
    is not one against every Agent call)."""
    return [
        old
        for old in former_tool_names(name)
        if all(
            _holds(args.get(key), value) for key, value in IMPLIED_ARGUMENTS.get(old, {}).items()
        )
    ]


def _holds(value: Any, wanted: Any) -> bool:
    # A tool's bool argument is validated leniently, so "true" runs it as True does.
    return value == wanted or (wanted is True and str(value).lower() == "true")


_SNAKE = re.compile(r"[a-z0-9_]+")


def original_tool_id(name: str) -> str:
    """The snake_case id a tool had before it was named like Claude Code's (decision 0063).

    What reads a tool's kind from the shape of its id (`read_`, `search_`, `_docx_`) reads it
    from this one: those rules were written for it, and it does not move when the tool does.
    A tool never renamed is its own original."""
    current = current_tool_name(name)
    if _SNAKE.fullmatch(current):
        return current
    return next((old for old in former_tool_names(current) if _SNAKE.fullmatch(old)), current)


def is_browser_tool(name: str) -> bool:
    """Whether `name` drives the browser panel: those tools all started as `browser_*`."""
    return original_tool_id(name).startswith("browser_")


# The words toolLabels.ts spells out too, so an id without a title reads alike in both.
_WORDS = {
    "pdf": "PDF",
    "xlsx": "Excel",
    "docx": "Word",
    "pptx": "PowerPoint",
    "python": "Python",
    "node": "Node",
    "xml": "XML",
    "url": "URL",
    "csv": "CSV",
    "mcp": "MCP",
}


def tool_title(name: str) -> str:
    """The title of a built-in tool. Any other id (a connector's, which its server names) is
    spelled out in words instead, so it does not pass for one of ours."""
    title = TOOL_TITLES.get(current_tool_name(name))
    if title is not None:
        return title
    words = [_WORDS.get(word, word) for word in name.split("_") if word]
    text = " ".join(words)
    return text[:1].upper() + text[1:] if text else name
