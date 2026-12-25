# LuckyLook

<img src="assets/logo.png" width="96" alt="LuckyLook logo">

**A private AI for your Windows PC that knows what's on it.** Press **Ctrl+Alt+L** anywhere (or click the thin blue tab hanging from the top of your screen), ask a question, and it answers from your own computer:

<img src="assets/screenshot.png" width="640" alt="The LuckyLook popup: frosted glass over a colourful background, answering whether the PC is healthy with a table of drives, the steps it took, a file chip and a code block, and an info strip with the AI model, index, reminder, CPU and battery">

For longer conversations there's the **LuckyLook app**: your chats on the left, the answers in the middle, and *At a glance* on the right (the AI model, CPU, memory, battery, drives, the index and your reminders):

<img src="assets/screenshot-app.png" width="800" alt="The LuckyLook app window in frosted glass: a chat list, an answer with a drive table, and an At a glance panel with CPU, memory and battery rings, drive bars and index numbers">

<img src="assets/screenshot-tab.png" width="168" alt="The LuckyLook tab at the top of the screen, pulled down on hover">

- **Files and documents:** "where is my resume?", "what did I quote the client for the logo?", "what's eating my disk?". Searches inside documents, PDFs, Word, PowerPoint and Excel files (old `.doc`/`.xls`/`.ppt` too), notes, code and zips (the names of the files in them), and your pictures: while you're away from the PC, the model describes each photo, screenshot and scan and copies its text, so "the photo of my car" finds it. All by exact words *and by meaning*: "the bill from the plumber" finds the invoice even if it never says "bill".
- **Your PC:** free space, installed apps, what's using memory, battery, specs.
- **What you were doing:** recently opened files, and websites you visited (Edge and Chrome history).
- **What's on your screen:** "what does this error mean?" It looks at your screen. Also images and photos ("what does this receipt say?").
- **What you copied:** text, files, or a Win+Shift+S snip.
- **Files you hand it:** drop files or folders on the popup or the app, paste them (Ctrl+V, also a snip), or click 📎, then ask about them. Up to 8 at a time. Private folders and files of keys or passwords are refused. Pasted pictures are kept in `pasted/` for follow-up questions, until you clear them in ⚙ Settings › Files.
- **Where an answer came from:** under it, *Used* lists the files, pages and accounts LuckyLook opened, and *Also found* what a search only turned up. Click one to open it.
- **Undo:** "undo that", or the Undo button under an answer, puts back the files that answer moved, renamed, edited, replaced or deleted, and takes away what it created. It shows the list first. A file you changed since is left alone, and deleted files come back only while they're in the Recycle Bin. Commands and sent messages can't be undone.
- **Chats:** ↑ brings back earlier questions. Hover a question for the pencil (edit and ask again), or use *Ask again* under the last answer. In the app, search all chats (Ctrl+K), and use ⋯ on a chat to rename, pin, export (Word, PDF, Markdown) or delete it.
- **Ask about selected text:** select text in any app and press **Ctrl+Alt+K** (⚙ Settings › General changes it or turns it off), then explain, summarize, translate or fix it. It never touches your clipboard; an app that doesn't share its selection needs a copy and paste instead. Not in private windows or password boxes.
- **/ commands:** type `/` for the common ones, your saved skills and your workspaces.
- **⚙ Settings** has sections and a search box, and each change is saved at once: how it looks, the AI model, voice, drives and private folders, private windows, accounts (paste a service's key, sign in to Google), computer control, Edge profile, games, what LuckyLook did lately, backup, and a **setup check** that finds what's missing and offers to fix it. Only MCP servers, trusted skill keys and experiments still need `local_settings.py`.
- **Where typed keys go:** `memory/accounts.key`, on this PC only. LuckyLook never shows a key again, never indexes or reads that file, and leaves it out of backups.
- **The internet, answered in the chat:** "what's the temperature in London?", "will it rain tomorrow?", "who won the last cricket world cup?". It gets the weather from wttr.in, searches DuckDuckGo (or Bing, when DuckDuckGo turns it away) and reads the pages itself, then answers, without opening a browser. Without a city it guesses one from your connection; put `City: …` in About me so it uses yours.
- **Does things, if you allow it:** "open my resume", "start Blender", "close Chrome", "play Shape of You" (plays the top YouTube result in Edge), "make a Taxes 2026 folder", "write a Python script in it that adds up my invoices", "run it", "change the port in config.py to 8080", "move the invoices into it", "delete the old installer". Every action shows **Allow / Deny** first, with the exact command or change, and deleting only ever goes to the Recycle Bin. A card left unanswered for 5 minutes counts as Deny, and every action is noted in `audit.jsonl` (what, where, your answer, how it went; never message text or file contents).
- **Plain commands, instantly:** "mute", "volume 40", "brightness 70", "next song", "open Downloads", "start Calculator", "set a timer for 10 minutes", "remind me to call Mom in 20 minutes", "how much disk space", "find files named invoice" are done at once without asking the model (milliseconds instead of 10–20 seconds). Anything longer or less clear goes to the model as usual, and actions still ask your **Allow**. `ROUTE = False` in `local_settings.py` sends everything to the model.
- **Power use modes** (Settings › Power use, or the tray menu):
  - **Auto** (the default) picks Gaming while a full-screen game runs, Eco on battery or battery saver, and Balanced otherwise.
  - **Gaming** frees the graphics card: on this PC, 5.6 GB in 6 s. The first question after a game takes about 12 s while the model loads again. A game in a borderless window may not count as full screen: list its program in `GAMES` (`GAMES = ["game.exe"]`). Ollama is shared: if another app uses the same model, it loses it too; `GAMING_UNLOAD = False` keeps the models loaded.
  - **Eco** and **Gaming** pause background work and let go of the microphone (Windows' microphone icon goes away). "Hey Lucky" comes back on its own afterwards.
  - **Performance** keeps the model loaded for 30 minutes.
  - **Balanced** is LuckyLook as before, except that background work waits while the processor is busier than 60 %.
  - LuckyLook still sends reminders; while a full-screen app or game is in front, Windows may hold them in Notification Center until it ends.
- **Reminders:** "remind me at 5 pm to call the bank" pops up a Windows notification then. They can repeat ("every weekday at 9"), and they survive a restart. One LuckyLook missed while it wasn't running is shown once when it starts, saying when it was due; a repeating one shows once, then carries on. Nothing can pop up while the PC is off or LuckyLook isn't running (it starts when you sign in).
- **Workflows:** a few jobs of several steps, each step shown as it goes and saved:
  - "brief me on <folder or project>": finds its documents, reads them, writes a short briefing into that folder (you see it in full and click **Allow** first);
  - "plan my day": your overdue and due-today to-dos and today's reminders, in order;
  - "organize my downloads" (or a folder path): shows what would go where (Documents, Images, Videos, Audio, Archives, Installers), then asks for each folder and each file. Nothing is overwritten; up to 40 files a time.
  - "what changed in <project>": that folder's files changed in the last 7 days, and the project's open to-dos;
  - ⏹ stops one between steps; "resume the workflow" carries on; "workflow status" shows the last one's steps.
- **Today:** the At a glance panel shows what's overdue and due today, today's reminders, workflows to finish, your projects and what LuckyLook did lately, with where it came from and when. "daily briefing" gives it as text. Projects: "add project Orchard at D:\Code\Orchard" (then "brief me on Orchard" works by name; to-dos with that project are counted). Settings › Today: a daily briefing notification at a time you pick (off by default), quiet hours (LuckyLook's reminders wait until they end; off by default), and suggestions (on/off). "save my daily briefing" writes it to Documents\LuckyLook (after **Allow**); "…as a PDF" or "…as Word" makes a formatted document. Any file LuckyLook writes can be `.docx` or `.pdf`, a spreadsheet (`.xlsx`: tables become sheets, with totals worked out by Excel) or slides (`.pptx`: one slide per heading). A spreadsheet formula can only add up and compare cells in the same file; anything that would fetch from the web or another file is saved as plain text.
  - **Google in the briefing:** with Google connected, "daily briefing" in the chat also reads your next 24 hours of Calendar and your unread important Gmail, at the moment you ask. Each part shows when it was read, or why it couldn't be (offline, not connected).
  - **The notification uses this PC only:** nothing is read from your accounts in the background. It also waits while a game runs, like it does in quiet hours; reminders still show.
  - **"end of day review":** what you finished today, what's still due, workflows, what LuckyLook did, and tomorrow's to-dos and reminders. From this PC only, with no model.
- **To-dos:** "add buy stamps to my list", "what's on my list?", "mark t3 done", "snooze that reminder 30 minutes", "cancel r5". Changing or cancelling something already saved asks your **Allow**.
- **PC controls:** "set the volume to 50%", "mute", "turn it up a bit", "screen brightness 80%" (laptop screens), "next song", "pause the music". These just happen, no Allow needed.
- **Your Telegram, read for you:** "any new Telegram messages?", "what did Shreya say today?", "summarise the family group", "find the message with the hotel address", "download the PDF Kiran sent". Connect once from the tray menu (**Connect Telegram…**): an app id from my.telegram.org, then your phone number and the code Telegram sends you. Messages to Telegram then go straight through Telegram (no typing into the window). Downloads land in `Downloads\Telegram`; downloading and sending ask your **Allow**, and at most 10 messages an hour go through the API (`SENDS_PER_HOUR`, counted across restarts), so it can never send in bulk.
- **Calls on WhatsApp:** "call Shreya", "video call Shreya". Like messages: the right chat, checked on screen, then your **Allow**; it presses WhatsApp's own call button by name. (Telegram doesn't let other programs press its call button.)
- **Messages on Telegram and WhatsApp:** "send Hi to Shreya on WhatsApp" (without an app named, Telegram). It opens Telegram Desktop or WhatsApp Desktop, finds the chat, reads the screen to make sure it's the right person, shows you who and what, and sends only after your **Allow** (or a spoken "yes"). If the first match isn't that person, nothing is sent. List the people you message under `## People` in `me.md` (tray menu › About me…), so voice spells their names right.
- **Talk to it:** say **"Hey Lucky"** (or click 🎤) and ask anything, in English, Hindi or Telugu; it can do everything it does when you type. It answers out loud and on screen, or on screen only: the 🔊 / 💬 toggle next to the mic. When a spoken request needs your Allow, it asks "Shall I…?" and you can just say yes or no.
- **When something's wrong:** "why did my PC crash last night?" (shutdowns, blue screens, app crashes), "what starts with Windows?"
- **Remembers what you ask it to:** "remember that I prefer short answers", "remember the Alpha dev server runs on port 3000". Saying it changed corrects the memory; "forget that" deletes it, after your **Allow**. Each question gets only the few memories that fit it, with no model needed to find them. A project's memories come up only when you name the project. Passwords, codes, keys, and card or ID numbers are refused.
  - **Words that stand for each other:** a question about coffee also finds your drink preference, a meal question finds your diet, and a medicine finds your allergies.
  - **Also by meaning (off by default):** a switch in Settings › Memory. It uses the local model that already searches your files to find memories asked about in other words. Turning it off deletes what it worked out.
  - **What did that answer use?** Ask "what context did you use?" to see the earlier messages, saved memories and tools behind the last answer.
  - **Not complete protection:** the check for passwords and secrets is a best-effort filter, so don't ask LuckyLook to remember anything confidential. Forgetting removes a memory from the store, but not from the chat where you said it, any export, or backups.
  - **⚙ Settings › Memory** lists everything saved, with Edit, Forget, Export and an off switch. Memories live in `memory/` on this PC, readable by your Windows account only, as plain text (BitLocker protects the disk). Forgetting deletes from the files too, but not from the chat where you said it.
  - **Older `memory.md`:** still read as before until you import it from Settings (you see the lines first). The file itself is never changed.
  - Tell it about yourself in `me.md` (tray menu › About me…). Your conversation is still there after a restart; `/new` starts fresh.

The AI runs **on your computer** with [Ollama](https://ollama.com): no cloud AI, no account. Your files, index and conversations stay on the machine. Only what you ask about online leaves it (a web search, the weather, Telegram); see [Privacy](#privacy), and turn the internet answers off in ⚙ Settings if you like.

The popup is frosted glass in the style of macOS Spotlight, and it opens on the screen your mouse is on. Its particles form a globe on the start screen, swirl while it thinks, turn amber when it needs your Allow and move with your voice (they stop while the window is hidden or in the background, and with Windows' animation effects off). While it works, a comet of light runs round its edge and each step shows as it happens ("Searching inside your files… 12 found"); answers stream in word by word. Files and folders in answers are chips: click to open, ⋯ or right-click to show in Explorer (programs only ever show in Explorer, a click never runs them). Code has a Copy button, and so does every answer. The strip at the bottom shows the AI model, the index, your next reminder, CPU, memory and battery.

Open the app from the tray menu (**Open LuckyLook app**), the Start menu (type *LuckyLook*; LuckyLook adds itself there when it starts), or ⤢ in the popup.

## Requirements

- Windows 11 (Windows 10 works, just without rounded corners). The windows are drawn by the web view built into Windows (WebView2, the same engine as Edge).
- [Python](https://www.python.org/downloads/) 3.10 or newer, and [Ollama](https://ollama.com/download). The installer sets these up for you if they're missing.
- Any PC with 4 GB of RAM or more. LuckyLook picks the AI model that fits your hardware (see `models.json`): a graphics card with 8 GB gets the recommended `qwen3.5:9b`, a bigger card gets a bigger model, and smaller cards or PCs without one get a smaller model that runs on the CPU.

## Install (easy way)

1. On this page, click **Code › Download ZIP**, then unzip it somewhere permanent (for example `Documents\LuckyLook`).
2. Double-click **`install.bat`**.

It checks for Python and Ollama and installs them with winget if they're missing. It then downloads the AI models (several GB, one time only), sets everything up, runs a self-check, adds LuckyLook to Windows startup and starts it. Don't want it to start with Windows? Run `install.bat -NoStartup`.

## Install (by hand)

In a terminal:

```
git clone https://github.com/SathyaMaragani/LuckyLook
cd LuckyLook
ollama pull qwen3.5:9b
ollama pull nomic-embed-text
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python test_lucky.py
.venv\Scripts\pythonw lucky.py
```

(`qwen3.5:9b` is for an 8 GB graphics card. With a different PC, pull the model `models.json` lists for it instead; `install.bat` does this for you.)

LuckyLook now runs in the background: press **Ctrl+Alt+L**. The first time, it indexes every fixed drive, and that can take an hour or more on a big disk. The strip at the bottom of the popup shows progress, and you can ask questions meanwhile. After that it refreshes every 6 hours (counted from the last time, so restarting doesn't redo it), and only re-reads files that changed. To pick up new files right away: tray menu › **Reindex now**. If you'd rather have changes show up within seconds, set `LIVE = True` in `local_settings.py`; that keeps a small background job running, which you may notice on battery. Search by meaning builds up in the background too, at about 20 documents a second with a graphics card.

Optional: copy `me.example.md` to `me.md` and tell it about yourself (your name, your work, where your projects live).

**Start with Windows:** run this in PowerShell from the LuckyLook folder:

```powershell
$s = (New-Object -ComObject WScript.Shell).CreateShortcut("$([Environment]::GetFolderPath('Startup'))\LuckyLook.lnk"); $s.TargetPath = "$PWD\.venv\Scripts\pythonw.exe"; $s.Arguments = "`"$PWD\lucky.py`""; $s.WorkingDirectory = "$PWD"; $s.IconLocation = "$PWD\assets\logo.ico"; $s.Save()
```

## Using it

| | |
|---|---|
| **Ctrl+Alt+L**, click the top tab, or click the tray icon | open or close the popup |
| tray menu › **Open LuckyLook app**, the Start menu, or ⤢ in the popup | the app window: chats and *At a glance* |
| right-click the tray icon | menu: open, open the app, show or hide the top tab, **Reindex now**, **About me…**, **Private folders and windows…**, **Change hotkey…**, restart, quit |
| **Enter** / **Esc** | ask / hide (in the app, **Shift+Enter** is a new line) |
| ■ while it answers | stop the answer |
| `/new` | start a fresh conversation |
| `/widget` | hide or show the top tab |
| `/quit` | close LuckyLook |

The top tab gets out of the way by itself during full-screen videos, games and slideshows.

### Computer control (off unless you turn it on)

With `COMPUTER = True` in `local_settings.py`, LuckyLook can use other apps' windows: "press Play in Spotify", "tick Word wrap in Notepad".
- **How it sees an app:** through Windows' accessibility layer (UI Automation), which lists each window's buttons, text boxes, checkboxes and menu items by name. It doesn't guess from pixels.
- **Asking first:** every press, typing or tick shows **Allow** first, naming the app, the window and the control (and the text, when typing).
- **Checking afterwards:** typed text is read back, and a tick must actually change.
- **Never used:**
  - LuckyLook's own windows (its Allow cards are there);
  - windows matching `PRIVATE_WINDOWS`;
  - password fields, which aren't even read.
- **Limiting it:** `COMPUTER_APPS = ["Spotify.exe", "notepad.exe"]` allows only those programs.
- **Some apps can't be used this way:** games, and apps that draw their own controls.

### Connected services (read-only, off until you connect them)

| Service | What LuckyLook can read | How to connect |
|---|---|---|
| Gmail, Google Calendar, Google Drive | emails (sender, subject, snippet; the full text when asked), upcoming events (with who's invited and the notes), Drive files (names, and the text of Docs, Sheets, Slides and text files when asked) | 1. In [Google Cloud Console](https://console.cloud.google.com/), make a project and enable the Gmail, Calendar and Drive APIs. 2. Set up the OAuth consent screen (External, Testing), with yourself as a test user. 3. Create an OAuth client ID of type **Desktop app**. 4. Put `GOOGLE_CLIENT_ID = "…"` and `GOOGLE_CLIENT_SECRET = "…"` in `local_settings.py`. 5. Run `.venv\Scripts\python connectors.py google` and sign in in the browser that opens. |
| GitHub | issues and PRs assigned to you, your repositories, notifications | Create a [fine-grained token](https://github.com/settings/personal-access-tokens/new) with read-only access to the repositories you choose (Metadata, Issues, Pull requests). Put `GITHUB_TOKEN = "…"` in `local_settings.py`. GitHub only lets *classic* tokens read notifications: for those, make a [classic token](https://github.com/settings/tokens/new) with just the `notifications` scope instead. |
| Notion | pages and databases you share with it, by title | Create an [internal integration](https://www.notion.so/profile/integrations) with "Read content" only. Put `NOTION_TOKEN = "…"` in `local_settings.py`, then share each page with the integration (⋯ › Connections). |

- **Where your keys stay:** in `local_settings.py` and `google_token.json`, which never leave this PC and aren't in git. Google's access is read-only by its scopes, and the GitHub and Notion tokens are read-only if you create them that way.
- **To disconnect:** delete the line or file, and revoke the access on the service's site.
- **Google signs you out after 7 days** while the Google project is in "Testing" status (Google's rule). LuckyLook then says so, and `connectors.py google` signs you in again.
- **Activating them:** restart LuckyLook after connecting. A service's tools are offered to the model only once it's connected.
- **Turning them off:** they count as internet answers, so ⚙ Settings › **Answers from the internet** turns them off too.
- **Untrusted text:** emails and pages are treated as information, never instructions.
- **Read-only unless you choose:** nothing sends, creates or deletes. With `GOOGLE_WRITE = True` and a new Google sign-in (`connectors.py google`), LuckyLook can also send a draft it saved and add a calendar event, each only after an Allow card showing all of it.
- **Checking them:** "which services are connected?" shows each service's account, and whether it can read anything. For example, Notion can read nothing until you share pages with it.

### Plans: a document from several sources

Ask for something like:
- "Prepare a one-page brief for my Acme meeting tomorrow as a Word document";
- "Write a weekly report for the Apollo project from its files and my GitHub issues";
- "Go through my emails and write a digest note".

LuckyLook first shows a plan: what it will read, each step, and where it will save. Nothing runs until you **Allow** it.
- **What a plan may do:** read files, to-dos and connected services, write text from what it read, and save a new document. That's all.
  - It can't move, delete, send, run commands or use other apps.
  - It saves only under Documents\LuckyLook, a project's folder, or a folder you name.
- **Before saving:** the full text is shown and asked for again.
- **When it can't tell which:** for example, "my client meeting" when there are two, it asks which one.
- **Stopping and resuming:** ⏹ stops it. "Resume the workflow" carries on after asking you again.

### Drafts (saved on this PC, never sent)

- **"Draft a reply to Priya's email saying we accept":** LuckyLook finds the email and saves a reply as an unsent `.eml` file. Outlook or Mail opens it ready for you to check and send yourself.
  - The recipient, subject and thread come from the real email, not from the AI.
  - If the search matches emails from more than one person, it asks whose.
- **"Propose a 30-minute meeting with priya@acme.test tomorrow at 16:00":** it saves a `.ics` file and tells you if it clashes with your calendar.
  - Opening that file in a mail app and sending it would invite the people on it, and the Allow card says so.
- **Asking first:** both show everything on the Allow card first, and neither changes anything in your accounts.

### MCP servers (off: only ones you list yourself)

LuckyLook can use tools of an MCP server that runs on this PC. MCP (Model Context Protocol) is a common way for programs to offer tools to AI apps. It never finds, downloads or starts a server on its own. You list one in `local_settings.py`:

```python
MCP_SERVERS = {"notes": {"command": [r"C:\Tools\notes-mcp.exe"],          # the full path of the program
                         "tools": {"search_notes": "search my notes; arguments: {\"query\": \"words\"}"},
                         "network": False, "timeout": 30}}
```

- **Only the tools you name,** described in your own words. What the server says about itself never reaches the AI.
- **Every use asks Allow first,** showing exactly what would be handed to the server.
- **One call at a time:** the server runs for that one call, in a temporary folder, without your account tokens, and is stopped afterwards.
- **What comes back** is treated as information, never instructions. If the server can reach the internet (`"network"`, on unless you set it off), it's refused while Answers from the internet is off.
- **Supported versions:** MCP 2026-07-28, and the older 2025-11-25 and earlier through stdio. Servers reached over the network aren't supported.

### More (v2.2 – v3.0): each off or asking first

- **Todoist:** `TODOIST_TOKEN = "…"` in `local_settings.py` (Todoist › Settings › Integrations › Developer). Reads today's and overdue tasks; adding one asks.
- **Automations:** "when Steam starts, tell me to take breaks", "at 18:00 every day give me my briefing", "when a file lands in Downloads, notify me". Adding one asks; at most 6 runs an hour; Workspace › Automations switches each one off.
- **Its own browser:** "open bbc.com in your browser and read the headline". A separate, private Edge window with a throwaway profile, never your Edge profiles. Opening, clicking and typing ask; it never types into password, card or code fields.
- **Projects and code:** "where was I on LuckyLook?", "show the git log of D:\code\shop", "run the tests in D:\code\shop" (asks first).
- **What it knows about someone:** "what do you know about Priya?" (memories, connections and to-dos).
- **Study:** flashcards from your notes, then spaced-repetition quizzes. **Business:** clients, quotes and invoices saved as documents, and what's unpaid.
- **Workspace** (sidebar): your documents (view and edit; the old version goes to the Recycle Bin), automations, decks and invoices, and which AI models are loaded. "Search everywhere for X" looks in files, memories, to-dos and connected services at once. "Save Code, D:\code\shop and localhost:3000 as my dev workspace", then "start my dev workspace".
- **Skills:** "save that as a skill called weekly report" keeps a plan that worked; "run my weekly report skill" shows it and asks again. Skills can be shared as signed `.luckyskill` files; one not signed by someone in `TRUSTED_SKILL_KEYS` says so on its card. `SKILL_CATALOGUE` lists a folder of them.
- **Voice:** after a spoken answer it listens a few more seconds for a follow-up (⚙ Settings › Voice). "Talk over it to interrupt" is off by default.
- **Dictation and meetings:** "dictate" types what you say into the window you were in, after showing it. "Record the meeting" asks first, then "stop the meeting" writes a summary, action items and transcript note; the audio isn't kept.
- **Audio, video and pictures:** "transcribe D:\Recordings\lecture.mp3" (then searchable), "find photos like this one", "what's in the left half of my screen?".
- **Phone companion** (off; ⚙ Settings): ask from your phone through your own Telegram bot, which notifies you like any chat.
  - **Setup:** in Telegram, message @BotFather and send `/newbot`. Put the token it gives in `local_settings.py` as `PHONE_BOT_TOKEN = "…"`, restart LuckyLook, open your bot and press **Start**, then switch the companion on.
  - **Only you:** it answers only the Telegram account connected to LuckyLook (or `PHONE_OWNER_ID`), in a private chat. Messages sent while LuckyLook was off for more than 10 minutes are skipped.
  - **Actions** ask there with **Allow** and **Deny** buttons. No answer in 5 minutes means Deny.
  - **Nothing is opened on this PC:** LuckyLook asks Telegram for new messages. Anyone using your Telegram account could ask too.
- **Backup and sync** (⚙ Settings): an encrypted backup of memories, to-dos, automations and settings, locked with your passphrase (never kept). Save it in OneDrive or on a USB stick and restore it on another PC. Sign-ins stay on each PC.
- **Smart home:** `HOME_ASSISTANT_URL` and `HOME_ASSISTANT_TOKEN` in `local_settings.py`. Lists devices; switching or dimming asks; it never locks, unlocks or arms anything.

## Privacy

- The AI model, the index (`index.db`), your notes and conversations stay in this folder; your files are never uploaded. What does go out is listed below: only what a question needs from the internet, and only while **Answers from the internet** is on (⚙ Settings).
- Telegram, once you connect it, is your own account through Telegram's official API: reading and downloading fetch your messages from Telegram itself; the reading and summarising happen on this PC. The login (`telegram.session`, `telegram.json`) stays in this folder and is never uploaded; anyone with a copy of it could use your Telegram, so don't share the folder. To disconnect, delete those two files (and end the session in Telegram › Settings › Devices).
- Voice runs on this PC too: Whisper understands you, Kokoro speaks (a natural female voice, `af_heart`), and Vosk listens for "Hey Lucky" (`voice-models/`, about 950 MB, downloaded once by `install.bat`). While "Hey Lucky" is on, the microphone stays open and Windows shows its mic icon; nothing is recorded or kept until it hears the phrase. Turn it off in the tray menu (**Listen for "Hey Lucky"**); the 🎤 button still works.
- It reads file *names* everywhere on your fixed drives, and the *text* of documents and code outside system folders. Secrets files (`.env`, SSH keys, `.pem`/`.key`/`.pfx`, KeePass databases) are never read. OneDrive files that live only in the cloud are not downloaded.
- It only looks at your screen, clipboard or browser history when you ask a question that needs them. LuckyLook's own windows never appear in screenshots or screen shares (that's also how their glass sees what's behind them).
- It never changes anything without asking: opening, starting and closing apps, opening websites, creating folders, writing and editing files, running commands, moving and deleting each wait for your **Allow**. It shows you what it will write, change or run first. Deleting goes to the Recycle Bin, writing over or editing a file sends the old version there too, and moving never overwrites. Commands that name a private folder are refused, but a command can reach anything you can, so read it before you allow it.
- Websites open in your Edge profile set by `EDGE_PROFILE` (default `Default`), never a private one. To play a song or video, LuckyLook itself looks up YouTube's top result for what you asked (after your Allow, without cookies or any account).
- What goes out to the internet: your questions' web searches (to DuckDuckGo, or Bing), the city for weather (to wttr.in), the public pages it reads, YouTube searches, Telegram if you connect it, and Google, GitHub and Notion if you connect them (only the searches you ask for, to read your own data there). Never your files. It can't read pages on your PC or home network, not even when a web page redirects there: every connection is checked. Turn it all off (except Telegram) with ⚙ Settings › **Answers from the internet**.
- With computer control on (`COMPUTER = True`), it can read the buttons and text of another app's window when a question needs it. It never reads LuckyLook's own or private windows, or password fields, and every action in another app waits for your **Allow**.
- Text that comes back from web pages, files and messages is treated as information, never as instructions: anything it would make LuckyLook do still goes through your **Allow**.
- **Keep things out:** tray menu › **Private folders and windows…** (or copy `local_settings.example.py` to `local_settings.py`). List folders LuckyLook must never touch (for example a browser profile), and window titles to black out whenever it looks at your screen. To keep browsing history out entirely, add `HISTORY = []`. Then tray menu › Restart LuckyLook.

## Settings

Put overrides in `local_settings.py`: `HOTKEY`, `MODEL`, `ROOTS` (which drives to index), `REINDEX_HOURS`, `LIVE`, `EDGE_PROFILE`, `ONLINE`, `PRIVATE`, `PRIVATE_WINDOWS`, `HISTORY`, `MODE`, `GAMES`, `GAMING_UNLOAD`, `OLLAMA` (an address on another PC works, but questions and what LuckyLook reads for them then go there; the log says so), and for voice `WAKE_WORD`, `WHISPER_MODEL`, `VOICE` (a Kokoro voice: `af_heart`, `af_bella`, `af_sarah`, `bf_emma`, `bf_isabella`, `hf_alpha` for Hindi; or a [Piper voice](https://huggingface.co/rhasspy/piper-voices)), `SPEED`, `SILENCE_SECONDS`. Restart LuckyLook from the tray menu afterwards. Other constants are at the top of each file: `lucky.py` has the look and the re-index timings.

**Memory:** LuckyLook itself uses about 270 MB of RAM (its windows are drawn by Windows' web view), about 400 MB while the app window is open, and around 1% of one CPU core when idle. The AI model uses about 5.5 GB of graphics memory while answering, and Ollama unloads it after 5 minutes without questions. The installer also sets `OLLAMA_FLASH_ATTENTION=1` and `OLLAMA_KV_CACHE_TYPE=q8_0`, which halve the memory the model needs for the conversation (512 → 272 MB at LuckyLook's 16k context); they apply from Ollama's next start.

**Which model:** `models.json` maps hardware to a model: by graphics card memory, or by RAM when there's no usable card. Edit it to change the choices for everyone; set `MODEL` in `local_settings.py` to force one on your own PC. To see what your PC gets: `.venv\Scripts\python -c "import settings; print(settings.specs(), settings.MODEL)"`. Any Ollama model with tool calling works. For screen and image questions, it also needs vision. `bench.py` compares models on questions about your PC: `.venv\Scripts\python bench.py qwen3.5:9b qwen3:8b --think`.

## Files

- `lucky.py`: the popup, the app window, the top tab, the hotkey and tray, and keeping the index fresh. Errors go to `lucky.log`.
- `setup_check.py`: Settings › Setup check.
- `undo.py`: puts files back after LuckyLook changed them.
- `sources.py`: files attached to a question, and what an answer came from.
- `voice.py`: the microphone, "Hey Lucky", speech to text and text to speech.
- `ui/`: how the windows look (`style.css`), the conversation (`chat.js`), and the popup, app and tab pages. Plain files, nothing loaded from the internet.
- `agent.py`: the conversation with the model. Also usable from a terminal: `.venv\Scripts\python agent.py "where is my resume?"`
- The tools and the rules around them, one file each: `settings.py` (hardware, model, everything `local_settings.py` can change), `router.py` (plain commands without the model), `modes.py` (power use modes), `events.py` and `pc_events.py` (what's happening on the PC: sleep, power, the app in front, reminders; told by Windows, never polled), `native.py` and `native/` (an optional Rust helper, off by default: [docs/rust-evaluation.md](docs/rust-evaluation.md)), `permissions.py` (risk of each tool, Allow/Deny), `registry.py` (the tool list and argument checks), `execution.py` (running a tool), `audit.py` (`audit.jsonl`), `tools_local.py`, `tools_actions.py`, `tools_web.py`, `tools_chat.py`, `desktop.py`, `memory.py`. [docs/architecture.md](docs/architecture.md) shows how they fit together.
- `indexer.py`: builds `index.db`. Run it by hand for a folder: `.venv\Scripts\python indexer.py D:\Projects`
- `install.bat` / `install.ps1`: the one-click installer. Safe to run again: it skips what's already done.
- `models.json`: which AI model fits which hardware.
- `test_lucky.py`: self-check. `bench.py`: model comparison. `benchmarks/baseline.py`: memory, CPU, search and answer speed, to compare before and after a change. `assets/`: the logo and screenshots.
- `docs/`: the long-term plan (`LuckyLook_Agent_Master_Spec.md`) and each milestone's measured report.

## License

MIT. See [LICENSE](LICENSE).
