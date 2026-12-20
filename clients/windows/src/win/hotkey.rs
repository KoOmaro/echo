//! Echo: the voice-command hotkey (Ctrl+Alt+Space), registered while the
//! Echo service's session runs. Presses are only counted here; the session
//! acts on them only when voice commands are on.

use std::sync::Arc;
use std::sync::atomic::{AtomicU32, Ordering};

use windows::Win32::UI::Input::KeyboardAndMouse::{MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, RegisterHotKey, VK_SPACE};
use windows::Win32::UI::WindowsAndMessaging::{GetMessageW, MSG, WM_HOTKEY};

/// Starts the hotkey thread; the returned poll gives the presses since the
/// last poll. None when another program holds the combination.
pub fn voice_hotkey() -> Option<Box<dyn FnMut() -> u32>> {
    let count = Arc::new(AtomicU32::new(0));
    let (ok_tx, ok_rx) = std::sync::mpsc::channel();
    let c = count.clone();
    std::thread::Builder::new()
        .name("freefall-hotkey".into())
        .spawn(move || {
            // SAFETY: a thread-bound hotkey (no window) and this thread's queue.
            unsafe {
                let ok = RegisterHotKey(None, 1, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_SPACE.0 as u32).is_ok();
                let _ = ok_tx.send(ok);
                if !ok {
                    return;
                }
                let mut msg = MSG::default();
                while GetMessageW(&mut msg, None, 0, 0).as_bool() {
                    if msg.message == WM_HOTKEY {
                        c.fetch_add(1, Ordering::Relaxed);
                    }
                }
            }
        })
        .ok()?;
    if !ok_rx.recv().unwrap_or(false) {
        return None;
    }
    Some(Box::new(move || count.swap(0, Ordering::Relaxed)))
}
