// v1.9 Phase F experiment: a Tauri host doing what LuckyLook's pywebview host does at rest (tray, hotkey, popup made
// only when first opened, a notification) and one real command over a pipe to a Python worker. Not used by LuckyLook.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::io::{BufRead, BufReader, Write};
use std::os::windows::process::CommandExt;
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};
use std::sync::Mutex;

use tauri::menu::{Menu, MenuItem};
use tauri::tray::TrayIconBuilder;
use tauri::{AppHandle, Manager, State, WebviewUrl, WebviewWindowBuilder};
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut, ShortcutState};
use tauri_plugin_notification::NotificationExt;

const READ_TOOLS: &[&str] = &["find_files", "find_folders", "search_content", "list_dir", "system_info"];

#[derive(Default)]
struct Worker(Mutex<Option<(Child, ChildStdin, BufReader<ChildStdout>)>>);

fn start_worker() -> std::io::Result<(Child, ChildStdin, BufReader<ChildStdout>)> {
    let here = std::path::Path::new(env!("CARGO_MANIFEST_DIR"));
    let python = here.join("..").join("..").join(".venv").join("Scripts").join("python.exe");
    let mut child = Command::new(python)
        .arg(here.join("worker.py"))
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .creation_flags(0x0800_0000) // no console window
        .spawn()?;
    let stdin = child.stdin.take().unwrap();
    let stdout = BufReader::new(child.stdout.take().unwrap());
    Ok((child, stdin, stdout))
}

#[tauri::command]
fn run_tool(worker: State<'_, Worker>, tool: String, args: serde_json::Value) -> Result<serde_json::Value, String> {
    if !READ_TOOLS.contains(&tool.as_str()) || !args.is_object() {
        return Err(format!("{tool} isn't allowed here")); // checked here, and again in the worker
    }
    let mut slot = worker.0.lock().map_err(|e| e.to_string())?;
    if slot.is_none() {
        *slot = Some(start_worker().map_err(|e| e.to_string())?); // started on first use
    }
    let (_, stdin, stdout) = slot.as_mut().unwrap();
    let line = serde_json::json!({ "tool": tool, "args": args }).to_string();
    writeln!(stdin, "{line}").map_err(|e| e.to_string())?;
    let mut reply = String::new();
    stdout.read_line(&mut reply).map_err(|e| e.to_string())?;
    serde_json::from_str(&reply).map_err(|e| e.to_string())
}

#[tauri::command]
fn selftest_done(app: AppHandle, report: serde_json::Value) {
    println!("{report}");
    let _ = std::io::stdout().flush();
    app.exit(0);
}

fn toggle(app: &AppHandle, query: &str) {
    if let Some(w) = app.get_webview_window("popup") {
        if w.is_visible().unwrap_or(false) {
            let _ = w.hide();
        } else {
            let _ = w.show();
            let _ = w.set_focus();
        }
        return;
    }
    let visible = query.is_empty();
    let _ = WebviewWindowBuilder::new(app, "popup", WebviewUrl::App(format!("index.html{query}").into()))
        .title("LuckyLook shell")
        .inner_size(640.0, 420.0)
        .decorations(false)
        .always_on_top(true)
        .visible(visible)
        .build();
}

fn main() {
    let selftest = std::env::args().any(|a| a == "--selftest");
    let warm = std::env::args().any(|a| a == "--warm");
    tauri::Builder::default()
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(|app, _shortcut, event| {
                    if event.state() == ShortcutState::Pressed {
                        toggle(app, "");
                    }
                })
                .build(),
        )
        .plugin(tauri_plugin_notification::init())
        .manage(Worker::default())
        .invoke_handler(tauri::generate_handler![run_tool, selftest_done])
        .setup(move |app| {
            let open = MenuItem::with_id(app, "open", "Open", true, None::<&str>)?;
            let note = MenuItem::with_id(app, "note", "Test notification", true, None::<&str>)?;
            let quit = MenuItem::with_id(app, "quit", "Quit", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&open, &note, &quit])?;
            TrayIconBuilder::new()
                .icon(app.default_window_icon().unwrap().clone())
                .tooltip("LuckyLook shell (experiment)")
                .menu(&menu)
                .on_menu_event(|app, e| match e.id.as_ref() {
                    "open" => toggle(app, ""),
                    "note" => {
                        let _ = app.notification().builder().title("LuckyLook shell").body("A test notification").show();
                    }
                    "quit" => app.exit(0),
                    _ => {}
                })
                .build(app)?;
            // Ctrl+Alt+Shift+L: not LuckyLook's own shortcut, so both can run side by side
            app.global_shortcut()
                .register(Shortcut::new(Some(Modifiers::CONTROL | Modifiers::ALT | Modifiers::SHIFT), Code::KeyL))?;
            if selftest || warm {
                toggle(app.handle(), if selftest { "?selftest" } else { "?warm" }); // hidden: never shown on the screen
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("couldn't start")
        .run(move |_app, event| {
            if let tauri::RunEvent::ExitRequested { api, code, .. } = event {
                if code.is_none() {
                    api.prevent_exit(); // no window is not a reason to quit: the tray stays
                }
            }
        });
}
