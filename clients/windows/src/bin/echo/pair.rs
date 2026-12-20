//! Pair phone: a card with a QR code the Echo app on the iPhone scans:
//! echo-pc://pair?host=<MagicDNS name or Tailscale IP>&port=8790&token=<token>.
//! Shown only while this window is open, never in a screenshot (excluded from
//! capture); "New token" makes a new one and unpairs every phone paired
//! before.

use std::cell::RefCell;

use freefall_windows::win::paint::{self, Palette, Rgba, Surface};
use qrcodegen::{QrCode, QrCodeEcc};
use windows::Win32::Foundation::{HINSTANCE, HWND, LPARAM, LRESULT, POINT, WPARAM};
use windows::Win32::Graphics::Gdi::{GetMonitorInfoW, MONITOR_DEFAULTTOPRIMARY, MONITORINFO, MonitorFromPoint};
use windows::Win32::UI::HiDpi::{GetDpiForMonitor, MDT_EFFECTIVE_DPI};
use windows::Win32::UI::Input::KeyboardAndMouse::VK_ESCAPE;
use windows::Win32::UI::WindowsAndMessaging::{
    CreateWindowExW, DefWindowProcW, DestroyWindow, GetCursorPos, IDC_ARROW, IDC_HAND, LoadCursorW, PostMessageW,
    RegisterClassW, SW_SHOW, SetCursor, SetForegroundWindow, SetWindowDisplayAffinity, ShowWindow,
    WDA_EXCLUDEFROMCAPTURE, WM_KEYDOWN, WM_LBUTTONUP, WM_MOUSEMOVE, WM_SETCURSOR, WNDCLASSW, WS_EX_LAYERED,
    WS_EX_TOOLWINDOW, WS_EX_TOPMOST, WS_POPUP,
};
use windows::core::{PCWSTR, w};

use crate::bar;

const CLASS: PCWSTR = w!("EchoPairWindow");

#[derive(Default)]
struct Pair {
    hwnd: HWND,
    owner: HWND,
    url: String,
    host: String,
    rotated: bool,
    hover: Option<u8>,
    origin: (i32, i32),
    k: f32,
    buttons: [(f32, f32, f32, f32); 2], // New token, Done (window pixels)
}

thread_local! {
    static PAIR: RefCell<Option<Pair>> = const { RefCell::new(None) };
}

pub fn register(instance: HINSTANCE) -> Result<(), String> {
    let class = WNDCLASSW {
        lpfnWndProc: Some(wndproc),
        hInstance: instance,
        hCursor: unsafe { LoadCursorW(None, IDC_ARROW) }.unwrap_or_default(),
        lpszClassName: CLASS,
        ..Default::default()
    };
    // SAFETY: registers our class with a static name.
    if unsafe { RegisterClassW(&class) } == 0 {
        return Err("could not register the pairing window class".into());
    }
    Ok(())
}

fn encode(s: &str) -> String {
    s.bytes()
        .map(|c| match c {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'_' | b'.' | b'~' => (c as char).to_string(),
            _ => format!("%{c:02X}"),
        })
        .collect()
}

pub fn pair_url(host: &str, port: u64, token: &str) -> String {
    format!(
        "echo-pc://pair?host={}&port={port}&token={}",
        encode(host),
        encode(token.trim())
    )
}

/// Opens the card (or refreshes it after a new token).
pub fn show(owner: HWND, host: &str, port: u64, token: &str) {
    let url = pair_url(host, port, token);
    let existing = PAIR.with(|p| {
        let mut p = p.borrow_mut();
        match p.as_mut() {
            Some(pr) => {
                pr.rotated = pr.url != url && !pr.url.is_empty();
                pr.url = url.clone();
                pr.host = host.to_string();
                true
            }
            None => false,
        }
    });
    if !existing {
        // SAFETY: a top-level card of our own class on this thread.
        let hwnd = unsafe {
            CreateWindowExW(
                WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW,
                CLASS,
                w!("Pair phone"),
                WS_POPUP,
                0,
                0,
                0,
                0,
                None,
                None,
                None,
                None,
            )
        };
        let Ok(hwnd) = hwnd else { return };
        // SAFETY: our own window.
        unsafe {
            let _ = SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE);
        }
        PAIR.with(|p| {
            *p.borrow_mut() = Some(Pair {
                hwnd,
                owner,
                url,
                host: host.to_string(),
                ..Default::default()
            })
        });
        // SAFETY: shows and focuses the card the user asked for.
        unsafe {
            let _ = ShowWindow(hwnd, SW_SHOW);
            let _ = SetForegroundWindow(hwnd);
        }
    }
    PAIR.with(|p| {
        if let Some(pr) = p.borrow_mut().as_mut() {
            draw(pr);
        }
    });
}

pub fn close() {
    let gone = PAIR.with(|p| p.borrow_mut().take());
    if let Some(mut pr) = gone {
        // Forget the token as soon as the card closes.
        pr.url.replace_range(.., &" ".repeat(pr.url.len()));
        pr.url.clear();
        // SAFETY: our own windows.
        unsafe {
            let _ = PostMessageW(Some(pr.owner), bar::WM_PAIR, WPARAM(0), LPARAM(0));
            let _ = DestroyWindow(pr.hwnd);
        }
    }
}

fn draw(pr: &mut Pair) {
    // On the monitor with the pointer, centred, at its scale.
    // SAFETY: plain monitor queries.
    let (k, work) = unsafe {
        let mut pt = POINT::default();
        let _ = GetCursorPos(&mut pt);
        let m = MonitorFromPoint(pt, MONITOR_DEFAULTTOPRIMARY);
        let mut info = MONITORINFO {
            cbSize: size_of::<MONITORINFO>() as u32,
            ..Default::default()
        };
        let _ = GetMonitorInfoW(m, &mut info);
        let (mut dx, mut dy) = (96u32, 96u32);
        let _ = GetDpiForMonitor(m, MDT_EFFECTIVE_DPI, &mut dx, &mut dy);
        (dx.max(96) as f32 / 96.0, info.rcWork)
    };
    let Ok(qr) = QrCode::encode_text(&pr.url, QrCodeEcc::Medium) else {
        return;
    };
    let p = Palette::current();
    let m = 18.0 * k;
    let cw = 380.0 * k;
    let n = qr.size() + 8; // with the quiet zone
    let cell = ((280.0 * k) / n as f32).floor().max(2.0);
    let qr_px = cell * n as f32;
    let title = paint::text("Pair your iPhone", 19.0 * k, 650, cw - 40.0 * k, false);
    let how = paint::text(
        "In Echo on your iPhone, open the PC tab (or Settings → PC) and tap Scan QR code.",
        13.0 * k,
        400,
        cw - 40.0 * k,
        true,
    );
    let host = paint::text(&format!("PC: {}", pr.host), 11.5 * k, 400, cw - 40.0 * k, false);
    let note_s = if pr.rotated {
        "New token made: phones paired before must scan this code again."
    } else {
        "This code lets a phone control this PC. Don't share it."
    };
    let note = paint::text(note_s, 11.5 * k, 500, cw - 40.0 * k, true);
    let new_t = paint::text("New token", 13.0 * k, 600, 140.0 * k, false);
    let done_t = paint::text("Done", 13.0 * k, 600, 140.0 * k, false);
    let (Ok(title), Ok(how), Ok(host), Ok(note), Ok(new_t), Ok(done_t)) = (title, how, host, note, new_t, done_t)
    else {
        return;
    };
    let mut y = 22.0 * k;
    let title_y = y;
    y += title.height + 6.0 * k;
    let how_y = y;
    y += how.height + 14.0 * k;
    let qr_y = y;
    y += qr_px + 12.0 * k;
    let host_y = y;
    y += host.height + 6.0 * k;
    let note_y = y;
    y += note.height + 16.0 * k;
    let bh = 36.0 * k;
    let btn_y = y;
    y += bh + 20.0 * k;
    let ch = y;
    let (ww, wh) = ((cw + 2.0 * m).ceil() as i32, (ch + 2.0 * m).ceil() as i32);
    let bw = (cw - 40.0 * k - 12.0 * k) / 2.0;
    pr.buttons = [
        (m + 20.0 * k, m + btn_y, bw, bh),
        (m + 20.0 * k + bw + 12.0 * k, m + btn_y, bw, bh),
    ];
    pr.k = k;
    let Ok(mut s) = Surface::new(ww, wh) else { return };
    let hover = pr.hover;
    let buttons = pr.buttons;
    let drawn = s.draw(|pen| {
        pen.shadow(m, m, cw, ch, 20.0 * k, k);
        pen.round_rect(m, m, cw, ch, 20.0 * k, pen.solid(p.surface.alpha(1.0 / p.surface.3)));
        pen.round_rect_line(m, m, cw, ch, 20.0 * k, p.hairline_strong, k);
        pen.text(&title, m + 20.0 * k, m + title_y, pen.solid(p.ink));
        pen.text(&how, m + 20.0 * k, m + how_y, pen.solid(p.ink2));
        // The code: dark modules on white, always (scanners want contrast).
        let qx = m + (cw - qr_px) / 2.0;
        let qy = m + qr_y;
        pen.round_rect(qx, qy, qr_px, qr_px, 10.0 * k, pen.solid(Rgba::hex(0xFFFFFF, 1.0)));
        let dark = pen.solid(Rgba::hex(0x000000, 1.0));
        for yy in 0..qr.size() {
            for xx in 0..qr.size() {
                if qr.get_module(xx, yy) {
                    pen.round_rect(
                        qx + (xx + 4) as f32 * cell,
                        qy + (yy + 4) as f32 * cell,
                        cell,
                        cell,
                        0.0,
                        dark.clone(),
                    );
                }
            }
        }
        pen.text(&host, m + 20.0 * k, m + host_y, pen.solid(p.ink2));
        pen.text(
            &note,
            m + 20.0 * k,
            m + note_y,
            pen.solid(if pr.rotated { p.landed } else { p.ink2 }),
        );
        for (i, (t, primary)) in [(&new_t, false), (&done_t, true)].into_iter().enumerate() {
            let (bx, by, bw, bh) = buttons[i];
            let hov = hover == Some(i as u8);
            let brush = if primary {
                let stops = p.primary_button_stops(hov, false);
                pen.linear(paint::v(bx, by), paint::v(bx + bw, by + bh), &stops)
            } else {
                pen.solid(if hov { p.hairline_strong } else { p.hairline })
            };
            pen.round_rect(bx, by, bw, bh, bh / 2.0, brush);
            let ink = if primary { Rgba::hex(0xFFFFFF, 1.0) } else { p.ink };
            pen.text(t, bx + (bw - t.width) / 2.0, by + (bh - t.height) / 2.0, pen.solid(ink));
        }
        Ok(())
    });
    if drawn.is_err() {
        return;
    }
    let x = (work.left + work.right) / 2 - ww / 2;
    let y = (work.top + work.bottom) / 2 - wh / 2;
    pr.origin = (x, y);
    let _ = s.present(pr.hwnd, x, y, 1.0);
}

fn button_at(pr: &Pair) -> Option<u8> {
    let mut pt = POINT::default();
    // SAFETY: a plain read.
    unsafe {
        let _ = GetCursorPos(&mut pt);
    }
    let (x, y) = ((pt.x - pr.origin.0) as f32, (pt.y - pr.origin.1) as f32);
    pr.buttons
        .iter()
        .position(|&(bx, by, bw, bh)| x >= bx && x < bx + bw && y >= by && y < by + bh)
        .map(|i| i as u8)
}

unsafe extern "system" fn wndproc(hwnd: HWND, msg: u32, wparam: WPARAM, lparam: LPARAM) -> LRESULT {
    match msg {
        WM_MOUSEMOVE => {
            PAIR.with(|p| {
                if let Ok(mut p) = p.try_borrow_mut()
                    && let Some(pr) = p.as_mut()
                {
                    let h = button_at(pr);
                    if h != pr.hover {
                        pr.hover = h;
                        draw(pr);
                    }
                }
            });
            LRESULT(0)
        }
        WM_LBUTTONUP => {
            let hit = PAIR.with(|p| p.try_borrow().ok().and_then(|p| p.as_ref().and_then(button_at)));
            let owner = PAIR.with(|p| p.try_borrow().ok().and_then(|p| p.as_ref().map(|pr| pr.owner)));
            match (hit, owner) {
                (Some(0), Some(owner)) => unsafe {
                    // SAFETY: asks the bar (our own window) for a new token.
                    let _ = PostMessageW(Some(owner), bar::WM_PAIR, WPARAM(1), LPARAM(0));
                },
                (Some(1), _) => close(),
                _ => {}
            }
            LRESULT(0)
        }
        WM_SETCURSOR => {
            let on = PAIR.with(|p| p.try_borrow().ok().and_then(|p| p.as_ref().and_then(button_at)));
            // SAFETY: sets the cursor shape.
            unsafe {
                let _ = SetCursor(LoadCursorW(None, if on.is_some() { IDC_HAND } else { IDC_ARROW }).ok());
            }
            LRESULT(1)
        }
        WM_KEYDOWN if wparam.0 as u16 == VK_ESCAPE.0 => {
            close();
            LRESULT(0)
        }
        // SAFETY: default handling.
        _ => unsafe { DefWindowProcW(hwnd, msg, wparam, lparam) },
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn the_pairing_url_is_exact_and_escaped() {
        assert_eq!(
            super::pair_url("pc.tail.ts.net", 8790, "ab-_C9\n"),
            "echo-pc://pair?host=pc.tail.ts.net&port=8790&token=ab-_C9"
        );
        assert_eq!(
            super::pair_url("h", 1, "a+b/c="),
            "echo-pc://pair?host=h&port=1&token=a%2Bb%2Fc%3D"
        );
    }
}
