"""The name a person reads for each built-in tool, kept apart from the id the model calls.

The id (`read_xlsx`) stays fixed: providers cache the tool list, and saved workflows, approval
rules and plugins name tools by it. The title ("Read spreadsheet") is what the workflow editor,
the task panel and the permission pages show (`/api/tools`, and the UI's generated copy), and
what a tool exported to another agent carries as its MCP `title`, so the app and a plugin built
on the same engine name a tool alike.

A title is a short imperative in sentence case: a verb, then the object where it tells two
tools apart. Word, Excel and PowerPoint files are a "Word document", a "spreadsheet" and a
"presentation".
"""

from __future__ import annotations

TOOL_TITLES: dict[str, str] = {
    # Files and folders
    "list_files": "Find files",
    "search_files": "Search text files",
    "search_documents": "Search documents",
    "read_file": "Read file",
    "write_file": "Write file",
    "edit_file": "Edit file",
    "edit_file_batch": "Edit file",
    "copy_file": "Copy file",
    "move_file": "Move file",
    "delete_file": "Delete file",
    "get_file_info": "Get file info",
    "convert_office_file": "Convert file",
    "request_folder_access": "Request folder access",
    "list_artifacts": "List artifacts",
    # Word
    "read_docx": "Read Word document",
    "write_docx": "Write Word document",
    "insert_docx_text": "Insert text in Word document",
    "replace_docx_text": "Replace text in Word document",
    "delete_docx_text": "Delete text in Word document",
    "edit_docx_structure": "Edit Word document structure",
    "add_docx_chart": "Add chart to Word document",
    "add_docx_image": "Add image to Word document",
    "embed_docx_file": "Embed file in Word document",
    "read_docx_review": "Read tracked changes and comments",
    "edit_docx_review": "Edit tracked changes and comments",
    "accept_docx_tracked_changes": "Accept tracked changes",
    "reject_docx_tracked_changes": "Reject tracked changes",
    # Excel
    "read_xlsx": "Read spreadsheet",
    "write_xlsx_cells": "Write spreadsheet cells",
    "modify_xlsx": "Change spreadsheet layout",
    "recalc_xlsx": "Recalculate spreadsheet",
    # PDF
    "read_pdf": "Read PDF",
    "search_pdf": "Search PDF",
    "write_pdf": "Write PDF",
    "modify_pdf": "Edit PDF",
    # PowerPoint
    "read_pptx": "Read presentation",
    "write_pptx": "Write presentation",
    "build_pptx_from_pages": "Build presentation from pages",
    "render_pptx_preview": "Preview slides",
    "check_pptx_delivery": "Check presentation",
    "read_pptx_design": "Read presentation design",
    "read_pptx_theme_colors": "Read theme colors",
    "edit_pptx_theme_colors": "Edit theme colors",
    "read_pptx_xml": "Read slide XML",
    "edit_pptx_xml": "Edit slide XML",
    "extract_pptx_template": "Extract presentation template",
    "fill_pptx_template": "Fill presentation template",
    "duplicate_pptx_slide": "Duplicate slide",
    "reorder_pptx_slide": "Reorder slide",
    "delete_pptx_slide": "Delete slide",
    "set_pptx_notes": "Set speaker notes",
    "set_pptx_transition": "Set slide transition",
    "set_pptx_background_image": "Set slide background",
    "list_pptx_transition_types": "List slide transitions",
    "list_pptx_shapes": "List shapes",
    "list_pptx_shape_types": "List shape types",
    "add_pptx_shape": "Add shape",
    "edit_pptx_shape": "Edit shape",
    "delete_pptx_shape": "Delete shape",
    "add_pptx_shape_effect": "Add shape effect",
    "match_pptx_shape_format": "Copy shape format",
    "edit_pptx_text": "Edit slide text",
    "edit_pptx_table_cell": "Edit table cell",
    "merge_pptx_table_cells": "Merge table cells",
    "add_pptx_chart": "Add chart to slide",
    "add_pptx_formula": "Add formula to slide",
    "add_pptx_hyperlink": "Add link",
    "add_pptx_image": "Add image to slide",
    "replace_pptx_image": "Replace image",
    "crop_pptx_image": "Crop image",
    "add_pptx_scrim": "Add text backdrop",
    "add_pptx_icon": "Add icon",
    "list_pptx_icons": "List icons",
    "recolor_pptx_icon": "Recolor icon",
    "add_pptx_audio": "Add audio",
    "add_pptx_video": "Add video",
    "add_pptx_animation": "Add animation",
    "list_pptx_animation_types": "List animations",
    "measure_picture": "Measure picture",
    "save_design_system": "Save design system",
    # Looking and checking
    "look_at_image": "Look at image",
    "look_at_page": "Look at page",
    "review_work": "Review work",
    # Web and images
    "web_search": "Search the web",
    "read_web_page": "Read webpage",
    "http_request": "Send web request",
    "search_images": "Search images",
    "search_licensed_images": "Search licensed images",
    "download_image": "Download image",
    # The app's browser (registered only where the desktop app's browser is reachable)
    "browser_navigate": "Open page",
    "browser_navigate_back": "Go back",
    "browser_snapshot": "Read page",
    "browser_read_text": "Read page text",
    "browser_screenshot": "Take screenshot",
    "browser_hover": "Hover",
    "browser_scroll": "Scroll page",
    "browser_wait_for": "Wait for page",
    "browser_tabs": "Manage tabs",
    "browser_copy": "Copy from page",
    "browser_paste": "Paste into page",
    "browser_click": "Click",
    "browser_click_at": "Click at point",
    "browser_type": "Type text",
    "browser_press_key": "Press key",
    "browser_fill_form": "Fill in form",
    "browser_select_option": "Choose option",
    "browser_steps": "Do steps on page",
    "browser_drag": "Drag",
    "browser_handle_dialog": "Answer dialog",
    "browser_file_upload": "Upload file",
    "browser_save_table": "Save table from page",
    "browser_save_pdf": "Save page as PDF",
    "browser_evaluate": "Run page script",
    # Scripts and background work
    "run_python_script": "Run Python script",
    "run_node_script": "Run Node script",
    "run_background_script": "Run script in background",
    "run_background_command": "Run command in background",
    "list_background_tasks": "List background tasks",
    "check_background_task": "Check background task",
    "kill_background_task": "Stop background task",
    "install_package": "Install package",
    "run_code_task": "Delegate to Code",
    # Sub-agents
    "spawn_agent": "Delegate to sub-agent",
    "spawn_agent_background": "Start sub-agent",
    "check_subagent_task": "Check sub-agent",
    "list_subagent_tasks": "List sub-agents",
    "stop_subagent": "Stop sub-agent",
    # Waiting and waking
    "sleep_for": "Wait",
    "sleep_until": "Wait until",
    "wake_on_event": "Wait for event",
    "signal_event": "Signal event",
    "list_wakes": "List wake-ups",
    "cancel_wake": "Cancel wake-up",
    # Conversation and planning
    "ask_user_question": "Ask a question",
    "answer_question_card": "Answer question",
    "exit_plan_mode": "Present plan",
    "task_create": "Add to-do",
    "task_update": "Update to-do",
    "task_list": "List to-dos",
    "remember": "Remember",
    "react_to_message": "React to message",
    "list_conversations": "List conversations",
    "read_conversation": "Read conversation",
    "send_to_conversation": "Send to conversation",
    # Skills, tools and connectors
    "load_skill": "Load skill",
    "read_skill_file": "Read skill file",
    "search_tools": "Search tools",
    "use_tool": "Use tool",
    "find_connector": "Find connector",
    "offer_connector": "Offer connector",
    "save_connector_file": "Save connector file",
    "list_secrets": "List secrets",
    # Scheduled tasks and workflows
    "list_scheduled_tasks": "List scheduled tasks",
    "create_scheduled_task": "Create scheduled task",
    "edit_scheduled_task": "Edit scheduled task",
    "pause_scheduled_task": "Pause scheduled task",
    "resume_scheduled_task": "Resume scheduled task",
    "delete_scheduled_task": "Delete scheduled task",
    "update_task_notes": "Update task notes",
    "draft_workflow": "Draft workflow",
    "revise_workflow": "Revise workflow",
    "test_workflow": "Test workflow",
}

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
    """The title of a built-in tool; for any other (a connector's) a readable form of its id."""
    title = TOOL_TITLES.get(name)
    if title is not None:
        return title
    words = [_WORDS.get(word, word) for word in name.split("_") if word]
    text = " ".join(words)
    return text[:1].upper() + text[1:] if text else name
