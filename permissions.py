"""Permissions: how risky each tool is, the Allow/Deny hook every action asks through, and the outcomes
an action can report besides success (denied, refused, failed, offline)."""


def ask_in_terminal(text):
    return input(f"\nLuckyLook wants to {text}. Allow? [y/N] ").strip().lower() == "y"


CONFIRM = ask_in_terminal  # ask() swaps in the popup's Allow/Deny
NO = "NOT DONE. The user clicked Deny, so nothing changed. Say that it was not done because they said no."
REFUSED = ('refused. Tell the user exactly: "You\'ve put that folder off limits for me, so I can\'t look in it." '
           "Don't give any other reason and don't try another way in.")


class Failed(str):
    """What an action returns when, after the user's Allow, it still didn't happen. run_tool records it as failed,
    so the answer and audit.jsonl never call it done (and no wording has to be matched to find out)."""

# What each tool may do. run_tool goes by this, and lucky.py notes what was done from it.
#   read    only looks (on this PC, or at the user's Telegram)
#   online  reads from the internet; refused while ONLINE is off
#   local   changes something small without asking: the volume, a reminder, a remembered fact
#   act     changes something or sends something, only after the user's Allow (the tool itself asks, at the right
#           moment: after its own checks, like the send limit or seeing the right chat on screen)
RISK = {**dict.fromkeys(["search_content", "search_meaning", "find_files", "find_folders", "read_file", "list_dir",
                         "system_info", "recent_files", "look_at_image", "look_at_screen", "clipboard", "browser_history",
                         "telegram_chats", "telegram_read", "telegram_search", "read_window"], "read"),
        **dict.fromkeys(["gmail", "calendar", "drive_files", "github", "notion_search", "connections", "todoist"], "online"),
        "browser": "online",  # reads public pages; opening, clicking and typing ask Allow inside (and are audited)
        "project": "read", "automation": "local",  # adding an automation asks Allow (a standing rule)
        "knowledge": "read", "code": "read",  # (code's "test" runs run_command inside: that asks Allow)
        "study": "local", "business": "local",  # their own records; a document is made by write_file inside (Allow)
        "search_everywhere": "read",  # (Gmail, Drive and Notion only when connected and ONLINE is on: checked inside)
        "home": "local",  # (lists without asking; switching anything asks Allow inside; locks never)
        "spending": "read",  # (only what the phone app was allowed to send)
        "transcribe": "read", "similar_images": "read",  # (v2.5: on this PC, the local models)
        "dictate": "act", "meeting": "local",  # the microphone: never offered to the model (registry), only routed
        "workspace": "local", "skill": "local",  # starting a workspace, running or importing a skill ask Allow inside
        **dict.fromkeys(["weather", "web_search", "read_webpage"], "online"),
        **dict.fromkeys(["remember", "remind_me", "pc_controls", "add_task", "change_task"], "local"),
        "list_tasks": "read",
        "forget_memory": "act",  # asks first: text in a page or file mustn't be able to wipe what the user saved
        **dict.fromkeys(["open_item", "open_app", "open_website", "close_app", "move_item", "create_folder", "write_file",
                         "email_reply_draft", "event_proposal", "mcp_call", "send_draft", "add_event", "todoist_add",
                         "edit_file", "run_command", "recycle_item", "undo", "send_message", "call", "telegram_download",
                         "use_window"], "act")}
OFFLINE = ("not looked up: answers from the internet are turned off (⚙ Settings › Answers from the internet). Tell the "
           "user that, and answer from this PC only.")
