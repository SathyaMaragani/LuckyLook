//! lucky-core: LuckyLook's native helper (a v1.8 experiment). A child process of LuckyLook that talks only over its
//! own stdin/stdout, one line each way:
//!   request:  <id>\t<command>[\t<argument>]          (commands: processes, stats, volume, volume_set, mute, watch)
//!   answer:   {"id":<id>,"ok":<json>} or {"id":<id>,"error":"..."}
//!   event:    {"event":"hello"|"changed"|"dropped"|"power"|"foreground", ...}
//! It never runs commands or opens anything; LuckyLook asks the user before any change, then calls this.
//! It exits as soon as its stdin closes (LuckyLook quit or crashed). No dependencies: Windows' own functions only.
#![allow(non_snake_case, clippy::upper_case_acronyms)]

use std::collections::BTreeSet;
use std::ffi::c_void;
use std::io::{self, BufRead, Write};
use std::sync::{Mutex, OnceLock};
use std::time::Duration;

type HANDLE = *mut c_void;
type HWND = *mut c_void;
const VERSION: u32 = 1;

// ---------- Windows functions ----------

#[repr(C)]
struct PROCESSENTRY32W { size: u32, usage: u32, pid: u32, heap: usize, module: u32, threads: u32, parent: u32,
                         base_pri: i32, flags: u32, exe: [u16; 260] }
#[repr(C)]
#[derive(Default, Clone, Copy)]
struct FILETIME { low: u32, high: u32 }
#[repr(C)]
struct MEMORYSTATUSEX { size: u32, load: u32, total: u64, avail: u64, rest: [u64; 5] }
#[repr(C)]
struct SYSTEM_POWER_STATUS { ac: u8, flag: u8, percent: u8, saver: u8, life: u32, full: u32 }
#[repr(C)]
struct GUID { a: u32, b: u16, c: u16, d: [u8; 8] }
#[repr(C)]
struct WNDCLASSW { style: u32, proc_: extern "system" fn(HWND, u32, usize, isize) -> isize, cls: i32, wnd: i32,
                   inst: HANDLE, icon: HANDLE, cursor: HANDLE, brush: HANDLE, menu: *const u16, name: *const u16 }
#[repr(C)]
struct MSG { hwnd: HWND, msg: u32, w: usize, l: isize, time: u32, x: i32, y: i32, private: u32 }

#[link(name = "kernel32")]
extern "system" {
    fn CreateToolhelp32Snapshot(flags: u32, pid: u32) -> HANDLE;
    fn Process32FirstW(snap: HANDLE, e: *mut PROCESSENTRY32W) -> i32;
    fn Process32NextW(snap: HANDLE, e: *mut PROCESSENTRY32W) -> i32;
    fn CloseHandle(h: HANDLE) -> i32;
    fn GetSystemTimes(idle: *mut FILETIME, kernel: *mut FILETIME, user: *mut FILETIME) -> i32;
    fn GlobalMemoryStatusEx(m: *mut MEMORYSTATUSEX) -> i32;
    fn GetSystemPowerStatus(s: *mut SYSTEM_POWER_STATUS) -> i32;
    fn CreateFileW(name: *const u16, access: u32, share: u32, sec: *mut c_void, disp: u32, flags: u32, tmpl: HANDLE) -> HANDLE;
    fn ReadDirectoryChangesW(dir: HANDLE, buf: *mut c_void, len: u32, subtree: i32, filter: u32, got: *mut u32,
                             ov: *mut c_void, done: *mut c_void) -> i32;
    fn OpenProcess(access: u32, inherit: i32, pid: u32) -> HANDLE;
    fn QueryFullProcessImageNameW(p: HANDLE, flags: u32, name: *mut u16, size: *mut u32) -> i32;
    fn GetModuleHandleW(name: *const u16) -> HANDLE;
}
#[link(name = "user32")]
extern "system" {
    fn RegisterClassW(c: *const WNDCLASSW) -> u16;
    fn CreateWindowExW(ex: u32, cls: *const u16, name: *const u16, style: u32, x: i32, y: i32, w: i32, h: i32,
                       parent: HWND, menu: HANDLE, inst: HANDLE, param: *mut c_void) -> HWND;
    fn GetMessageW(m: *mut MSG, h: HWND, a: u32, b: u32) -> i32;
    fn TranslateMessage(m: *const MSG) -> i32;
    fn DispatchMessageW(m: *const MSG) -> isize;
    fn DefWindowProcW(h: HWND, m: u32, w: usize, l: isize) -> isize;
    fn SetWinEventHook(min: u32, max: u32, module: HANDLE, f: extern "system" fn(HANDLE, u32, HWND, i32, i32, u32, u32),
                       pid: u32, tid: u32, flags: u32) -> HANDLE;
    fn GetWindowThreadProcessId(h: HWND, pid: *mut u32) -> u32;
}
#[link(name = "ole32")]
extern "system" {
    fn CoInitializeEx(r: *mut c_void, flags: u32) -> i32;
    fn CoCreateInstance(cls: *const GUID, outer: *mut c_void, ctx: u32, iid: *const GUID, out: *mut *mut c_void) -> i32;
}

fn wide(s: &str) -> Vec<u16> { s.encode_utf16().chain(Some(0)).collect() }
fn from_wide(w: &[u16]) -> String { String::from_utf16_lossy(&w[..w.iter().position(|&c| c == 0).unwrap_or(w.len())]) }

// ---------- output: one JSON line at a time, from any thread ----------

fn json(s: &str) -> String {
    let mut o = String::with_capacity(s.len() + 2);
    o.push('"');
    for c in s.chars() {
        match c {
            '"' => o.push_str("\\\""), '\\' => o.push_str("\\\\"), '\n' => o.push_str("\\n"), '\r' => o.push_str("\\r"),
            c if (c as u32) < 0x20 => o.push_str(&format!("\\u{:04x}", c as u32)),
            c => o.push(c),
        }
    }
    o.push('"');
    o
}

fn say(line: &str) {
    static OUT: Mutex<()> = Mutex::new(());
    let _g = OUT.lock().unwrap();
    let mut out = io::stdout().lock();
    let _ = writeln!(out, "{line}");
    let _ = out.flush();
}

// ---------- the commands ----------

fn processes() -> Result<String, String> {
    unsafe {
        let snap = CreateToolhelp32Snapshot(0x2, 0); // TH32CS_SNAPPROCESS
        if snap as isize == -1 { return Err("can't list processes".into()); }
        let mut e: PROCESSENTRY32W = std::mem::zeroed();
        e.size = std::mem::size_of::<PROCESSENTRY32W>() as u32;
        let mut items = Vec::new();
        let mut ok = Process32FirstW(snap, &mut e);
        while ok != 0 {
            items.push(format!("[{},{},{}]", e.pid, e.parent, json(&from_wide(&e.exe))));
            ok = Process32NextW(snap, &mut e);
        }
        CloseHandle(snap);
        Ok(format!("[{}]", items.join(",")))
    }
}

fn ticks(f: FILETIME) -> u64 { ((f.high as u64) << 32) | f.low as u64 }

fn stats() -> Result<String, String> {
    static LAST: Mutex<Option<(u64, u64)>> = Mutex::new(None); // (idle, total) at the previous call
    unsafe {
        let (mut i, mut k, mut u) = (FILETIME::default(), FILETIME::default(), FILETIME::default());
        GetSystemTimes(&mut i, &mut k, &mut u);
        let (idle, total) = (ticks(i), ticks(k) + ticks(u)); // kernel time includes idle time
        let mut last = LAST.lock().unwrap();
        let cpu = match *last {
            Some((pi, pt)) if total > pt => format!("{:.1}", 100.0 * (1.0 - (idle - pi) as f64 / (total - pt) as f64)),
            _ => "null".into(), // the first call has nothing to compare with
        };
        *last = Some((idle, total));
        let mut m: MEMORYSTATUSEX = std::mem::zeroed();
        m.size = std::mem::size_of::<MEMORYSTATUSEX>() as u32;
        GlobalMemoryStatusEx(&mut m);
        let mut p: SYSTEM_POWER_STATUS = std::mem::zeroed();
        GetSystemPowerStatus(&mut p);
        let battery = if p.flag == 128 || p.percent == 255 { "null".into() } else { p.percent.to_string() }; // 128: no battery
        Ok(format!("{{\"cpu_pct\":{cpu},\"memory_pct\":{},\"memory_total_gb\":{:.1},\"on_ac\":{},\"battery_pct\":{battery}}}",
                   m.load, m.total as f64 / 1e9, if p.ac == 1 { "true" } else if p.ac == 0 { "false" } else { "null" }))
    }
}

// The default speakers' IAudioEndpointVolume, as Python's desktop.speakers() gets it (same Windows calls).
unsafe fn com(obj: *mut c_void, index: usize) -> *const c_void { *(*(obj as *const *const *const c_void)).add(index) }
unsafe fn release(obj: *mut c_void) {
    let f: extern "system" fn(*mut c_void) -> u32 = std::mem::transmute(com(obj, 2));
    f(obj);
}

unsafe fn speakers() -> Result<*mut c_void, String> {
    CoInitializeEx(std::ptr::null_mut(), 0x2); // apartment-threaded, like Python's CoInitialize
    let cls = GUID { a: 0xBCDE0395, b: 0xE52F, c: 0x467C, d: [0x8E, 0x3D, 0xC4, 0x57, 0x92, 0x91, 0x69, 0x2E] };
    let iid = GUID { a: 0xA95664D2, b: 0x9614, c: 0x4F35, d: [0xA7, 0x46, 0xDE, 0x8D, 0xB6, 0x36, 0x17, 0xE6] };
    let vol_iid = GUID { a: 0x5CDF2C82, b: 0x841E, c: 0x4546, d: [0x97, 0x22, 0x0C, 0xF7, 0x40, 0x78, 0x22, 0x9A] };
    let mut en = std::ptr::null_mut();
    if CoCreateInstance(&cls, std::ptr::null_mut(), 1, &iid, &mut en) < 0 { return Err("no audio devices".into()); }
    let mut dev = std::ptr::null_mut();
    let get: extern "system" fn(*mut c_void, i32, i32, *mut *mut c_void) -> i32 = std::mem::transmute(com(en, 4));
    let hr = get(en, 0, 1, &mut dev); // GetDefaultAudioEndpoint(render, multimedia)
    release(en);
    if hr < 0 { return Err("no speakers".into()); }
    let mut vol = std::ptr::null_mut();
    let act: extern "system" fn(*mut c_void, *const GUID, u32, *mut c_void, *mut *mut c_void) -> i32 =
        std::mem::transmute(com(dev, 3));
    let hr = act(dev, &vol_iid, 1, std::ptr::null_mut(), &mut vol);
    release(dev);
    if hr < 0 { return Err("no volume control".into()); }
    Ok(vol)
}

fn volume(set: Option<f32>, mute: Option<bool>) -> Result<String, String> {
    unsafe {
        let v = speakers()?;
        let null = std::ptr::null::<GUID>();
        if let Some(level) = set {
            let f: extern "system" fn(*mut c_void, f32, *const GUID) -> i32 = std::mem::transmute(com(v, 7));
            f(v, level, null);
        }
        if let Some(m) = mute {
            let f: extern "system" fn(*mut c_void, i32, *const GUID) -> i32 = std::mem::transmute(com(v, 14));
            f(v, m as i32, null);
        }
        let (mut level, mut muted) = (0f32, 0i32);
        let gl: extern "system" fn(*mut c_void, *mut f32) -> i32 = std::mem::transmute(com(v, 9));
        let gm: extern "system" fn(*mut c_void, *mut i32) -> i32 = std::mem::transmute(com(v, 15));
        gl(v, &mut level);
        gm(v, &mut muted);
        release(v);
        Ok(format!("{{\"volume\":{},\"muted\":{}}}", (level * 100.0).round(), muted != 0))
    }
}

// ---------- events ----------

/// Watches a folder tree (ReadDirectoryChangesW, the same call indexer.Watcher makes). Like it, a change in the
/// moment between answering and the thread's first read is missed (a full index pass catches those). Changes are collected and sent
/// at most twice a second, each path once: a burst of thousands becomes a few lines. LuckyLook still applies its own
/// rules (private folders, what's worth indexing) to every path before using it.
fn watch(root: String) -> Result<String, String> {
    let handle = unsafe {
        CreateFileW(wide(&root).as_ptr(), 0x1, 0x7, std::ptr::null_mut(), 3, 0x02000000, std::ptr::null_mut())
    };
    if handle as isize == -1 || handle.is_null() { return Err(format!("can't watch {root}")); }
    let handle = handle as usize; // (moved to the thread)
    static PENDING: OnceLock<Mutex<(BTreeSet<String>, bool)>> = OnceLock::new();
    let pending = PENDING.get_or_init(|| {
        std::thread::spawn(|| loop { // one sender for every watched folder
            std::thread::sleep(Duration::from_millis(500));
            let (paths, dropped) = {
                let mut p = PENDING.get().unwrap().lock().unwrap();
                (std::mem::take(&mut p.0), std::mem::replace(&mut p.1, false))
            };
            if dropped { say("{\"event\":\"dropped\"}"); }
            if !paths.is_empty() {
                let list: Vec<String> = paths.iter().map(|p| json(p)).collect();
                say(&format!("{{\"event\":\"changed\",\"paths\":[{}]}}", list.join(",")));
            }
        });
        Mutex::new((BTreeSet::new(), false))
    });
    std::thread::spawn(move || {
        let mut buf = vec![0u8; 1 << 20];
        let mut got = 0u32;
        let base = root.trim_end_matches('\\').to_string();
        while unsafe { ReadDirectoryChangesW(handle as HANDLE, buf.as_mut_ptr() as *mut c_void, buf.len() as u32, 1,
                                             0x1 | 0x2 | 0x8 | 0x10, &mut got, std::ptr::null_mut(), std::ptr::null_mut()) } != 0 {
            let mut p = pending.lock().unwrap();
            if got == 0 { p.1 = true; continue; } // Windows dropped some: only a full pass can catch up
            let mut off = 0usize;
            loop { // FILE_NOTIFY_INFORMATION: next offset, action, name length (bytes), name (UTF-16)
                let next = u32::from_le_bytes(buf[off..off + 4].try_into().unwrap()) as usize;
                let len = u32::from_le_bytes(buf[off + 8..off + 12].try_into().unwrap()) as usize;
                let name: Vec<u16> = buf[off + 12..off + 12 + len].chunks(2).map(|c| u16::from_le_bytes([c[0], c[1]])).collect();
                p.0.insert(format!("{base}\\{}", String::from_utf16_lossy(&name)));
                if next == 0 { break; }
                off += next;
            }
        }
    });
    Ok("true".into())
}

fn exe_name(pid: u32) -> String {
    unsafe {
        let p = OpenProcess(0x1000, 0, pid); // PROCESS_QUERY_LIMITED_INFORMATION
        if p.is_null() { return String::new(); }
        let mut buf = [0u16; 1024];
        let mut size = buf.len() as u32;
        let ok = QueryFullProcessImageNameW(p, 0, buf.as_mut_ptr(), &mut size);
        CloseHandle(p);
        if ok == 0 { return String::new(); }
        let full = from_wide(&buf[..size as usize]);
        full.rsplit('\\').next().unwrap_or("").to_string() // the program's name only, never its window title
    }
}

extern "system" fn on_foreground(_: HANDLE, _: u32, hwnd: HWND, _: i32, _: i32, _: u32, _: u32) {
    let mut pid = 0u32;
    unsafe { GetWindowThreadProcessId(hwnd, &mut pid) };
    say(&format!("{{\"event\":\"foreground\",\"pid\":{pid},\"exe\":{}}}", json(&exe_name(pid))));
}

extern "system" fn on_message(h: HWND, msg: u32, w: usize, l: isize) -> isize {
    if msg == 0x218 { // WM_POWERBROADCAST
        let what = match w { 4 => "suspend", 7 => "resume", 18 => "resume", 10 => "power_status", _ => "" };
        if !what.is_empty() { say(&format!("{{\"event\":\"power\",\"what\":\"{what}\"}}")); }
        return 1;
    }
    unsafe { DefWindowProcW(h, msg, w, l) }
}

/// A hidden window that Windows tells about sleep, resume and power changes, plus a hook for the app in front.
/// Nothing is polled: this thread sleeps in GetMessageW until Windows has something to say.
fn events() {
    std::thread::spawn(|| unsafe {
        let name = wide("LuckyCoreEvents");
        let inst = GetModuleHandleW(std::ptr::null());
        let cls = WNDCLASSW { style: 0, proc_: on_message, cls: 0, wnd: 0, inst, icon: std::ptr::null_mut(),
                              cursor: std::ptr::null_mut(), brush: std::ptr::null_mut(), menu: std::ptr::null(),
                              name: name.as_ptr() };
        RegisterClassW(&cls);
        // a top-level window that's never shown (message-only windows don't get power broadcasts)
        CreateWindowExW(0, name.as_ptr(), name.as_ptr(), 0, 0, 0, 0, 0, std::ptr::null_mut(), std::ptr::null_mut(),
                        inst, std::ptr::null_mut());
        SetWinEventHook(3, 3, std::ptr::null_mut(), on_foreground, 0, 0, 0x0); // EVENT_SYSTEM_FOREGROUND, out of context
        let mut m: MSG = std::mem::zeroed();
        while GetMessageW(&mut m, std::ptr::null_mut(), 0, 0) > 0 {
            TranslateMessage(&m);
            DispatchMessageW(&m);
        }
    });
}

fn main() {
    say(&format!("{{\"event\":\"hello\",\"version\":{VERSION}}}"));
    events();
    for line in io::stdin().lock().lines() { // ends when LuckyLook closes our stdin: then so do we
        let Ok(line) = line else { break };
        let mut parts = line.splitn(3, '\t');
        let (id, cmd, arg) = (parts.next().unwrap_or(""), parts.next().unwrap_or(""), parts.next().unwrap_or(""));
        let Ok(id) = id.parse::<u64>() else { continue };
        let answer = match cmd {
            "processes" => processes(),
            "stats" => stats(),
            "volume" => volume(None, None),
            "volume_set" => match arg.parse::<u8>() {
                Ok(n) if n <= 100 => volume(Some(n as f32 / 100.0), if n > 0 { Some(false) } else { None }),
                _ => Err("volume must be 0-100".into()),
            },
            "mute" => match arg { "on" => volume(None, Some(true)), "off" => volume(None, Some(false)), _ => Err("on or off".into()) },
            "watch" => watch(arg.to_string()),
            _ => Err(format!("no command {cmd}")),
        };
        say(&match answer {
            Ok(v) => format!("{{\"id\":{id},\"ok\":{v}}}"),
            Err(e) => format!("{{\"id\":{id},\"error\":{}}}", json(&e)),
        });
    }
}
