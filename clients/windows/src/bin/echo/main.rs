//! Echo.exe: the Echo bar, Echo's visible app on Windows.
//!
//! A pill at the top of the screen (always on top, hidden from screen
//! capture, never taking focus unless the user types in it) that shows what
//! Echo is doing and takes tasks, voice, Live and Stop. One launch gets
//! everything: the bar starts the Echo bridge (which runs the Freefall brain
//! and client) when it is not running, and talks to it over its loopback-only
//! port with the same messages as the phone.

#![cfg_attr(not(test), windows_subsystem = "windows")]

#[cfg(windows)]
mod bar;
#[cfg(windows)]
mod link;
mod menu;
#[cfg(windows)]
mod pair;
#[cfg(windows)]
mod store;

#[cfg(windows)]
fn main() {
    use windows::Win32::Foundation::{ERROR_ALREADY_EXISTS, GetLastError, LPARAM, WPARAM};
    use windows::Win32::System::Threading::CreateMutexW;
    use windows::Win32::UI::HiDpi::{DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2, SetProcessDpiAwarenessContext};
    use windows::Win32::UI::WindowsAndMessaging::{FindWindowW, PostMessageW};
    use windows::core::w;

    let pair_now = std::env::args().any(|a| a == "--pair");
    // Started with Windows: the bar keeps the place and visibility it had.
    // Started by the user (shortcut, Start menu): it shows.
    let at_login = std::env::args().any(|a| a == "--autostart");
    // SAFETY: process-wide setup calls before any window exists.
    unsafe {
        let _ = SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
        // One bar: a second launch shows the first one (and its pairing code).
        let _mutex = CreateMutexW(None, false, w!("Local\\EchoBar"));
        if GetLastError() == ERROR_ALREADY_EXISTS {
            if let Ok(h) = FindWindowW(bar::CLASS, None) {
                let _ = PostMessageW(Some(h), bar::WM_SHOW, WPARAM(pair_now as usize), LPARAM(0));
            }
            return;
        }
        std::mem::forget(_mutex);
    }
    if let Err(e) = bar::run(pair_now, at_login) {
        store::log(&format!("Echo bar stopped: {e}"));
    }
}

#[cfg(not(windows))]
fn main() {
    eprintln!("The Echo bar runs on Windows.");
}
