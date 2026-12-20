//! Echo's right-click menu, drawn like the bar: a dark rounded panel with
//! switches for the things you turn on and off, a Haiku / Luna choice for the
//! model, and plain rows for the rest. Kept out of screenshots like the bar.
//!
//! Choices go back to the bar as `WM_APP + 0x57` messages (wparam: an `Act`);
//! switches stay open so several can be flipped, the rest close the menu.

use std::cell::RefCell;

use freefall_windows::win::paint::{self, Palette, Pen, Rgba, Surface};
use windows::Win32::Foundation::{HINSTANCE, HWND, LPARAM, LRESULT, POINT, WPARAM};
use windows::Win32::Graphics::Gdi::{GetMonitorInfoW, MONITOR_DEFAULTTONEAREST, MONITORINFO, MonitorFromPoint};
use windows::Win32::UI::HiDpi::{GetDpiForMonitor, MDT_EFFECTIVE_DPI};
use windows::Win32::UI::Input::KeyboardAndMouse::{
    GetAsyncKeyState, TME_LEAVE, TRACKMOUSEEVENT, TrackMouseEvent, VK_DOWN, VK_ESCAPE, VK_LBUTTON, VK_RBUTTON,
    VK_RETURN, VK_UP,
};
use windows::Win32::UI::WindowsAndMessaging::{
    CreateWindowExW, DefWindowProcW, DestroyWindow, GetCursorPos, GetForegroundWindow, GetMessageExtraInfo, IDC_ARROW,
    IsWindow, KillTimer, LoadCursorW, PostMessageW, RegisterClassW, SW_SHOW, SetForegroundWindow, SetTimer,
    SetWindowDisplayAffinity, ShowWindow, WA_INACTIVE, WDA_EXCLUDEFROMCAPTURE, WM_ACTIVATE, WM_APP, WM_DESTROY,
    WM_KEYDOWN, WM_LBUTTONUP, WM_MOUSEMOVE, WM_TIMER, WNDCLASSW, WS_EX_LAYERED, WS_EX_TOOLWINDOW, WS_EX_TOPMOST,
    WS_POPUP,
};
use windows::core::{PCWSTR, w};

pub const CLASS: PCWSTR = w!("EchoMenuWindow");
/// To the bar: the user chose `wparam` (an `Act`).
pub const WM_MENU: u32 = WM_APP + 0x57;
const WM_MOUSELEAVE: u32 = 0x02A3;
const T_WATCH: usize = 1;
const EVENT_TAG: i64 = freefall_client_core::safety::EVENT_TAG;

#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Act {
    Stop = 1,
    Live,
    Voice,
    Haiku,
    Luna,
    Autostart,
    Pair,
    Hide,
    Quit,
}

impl Act {
    pub fn from(n: usize) -> Option<Act> {
        use Act::*;
        [Stop, Live, Voice, Haiku, Luna, Autostart, Pair, Hide, Quit]
            .into_iter()
            .find(|a| *a as usize == n)
    }
}

/// What the menu shows as on or off when it opens.
#[derive(Clone, Copy, Default)]
pub struct State {
    pub busy: bool,
    pub live: bool,
    pub voice: bool,
    pub luna: bool,
    pub autostart: bool,
    pub hotkey: bool,
}

#[derive(Clone, Copy, PartialEq)]
enum Row {
    Plain(Act),
    Switch(Act),
    Model,
    Line,
}

struct Menu {
    hwnd: HWND,
    owner: HWND,
    front: HWND,
    state: State,
    rows: Vec<Row>,
    hover: Option<Hot>,
    k: f32,
    pos: (i32, i32),
    hits: Vec<(Hot, (f32, f32, f32, f32))>,
    surface: Option<(i32, i32, Surface)>,
    tracking: bool,
}

#[derive(Clone, Copy, PartialEq, Debug)]
enum Hot {
    Row(usize),
    Haiku,
    Luna,
}

thread_local! {
    static MENU: RefCell<Option<Menu>> = const { RefCell::new(None) };
}

const W: f32 = 264.0;
const ROW: f32 = 36.0;
const PAD: f32 = 7.0;
const MARGIN: f32 = 16.0;

fn label(a: Act, s: &State) -> (&'static str, Option<&'static str>) {
    match a {
        Act::Stop => ("Stop the task", None),
        Act::Live => ("Live conversation", None),
        Act::Voice => ("Push to talk", Some("Ctrl+Alt+Space")),
        Act::Autostart => ("Start with Windows", None),
        Act::Pair => ("Pair your phone…", None),
        Act::Hide => ("Hide", Some(if s.hotkey { "Ctrl+Alt+E" } else { "" })),
        Act::Quit => ("Quit Echo", None),
        Act::Haiku | Act::Luna => ("Model", None),
    }
}

fn is_on(a: Act, s: &State) -> bool {
    match a {
        Act::Live => s.live,
        Act::Voice => s.voice,
        Act::Autostart => s.autostart,
        _ => false,
    }
}

pub fn register(instance: HINSTANCE) -> Result<(), String> {
    // SAFETY: registers our window class.
    unsafe {
        let class = WNDCLASSW {
            lpfnWndProc: Some(wndproc),
            hInstance: instance,
            hCursor: LoadCursorW(None, IDC_ARROW).unwrap_or_default(),
            lpszClassName: CLASS,
            ..Default::default()
        };
        if RegisterClassW(&class) == 0 {
            return Err("could not register the menu's window class".into());
        }
    }
    Ok(())
}

/// Opens the menu at the pointer (closing one already open).
pub fn open(owner: HWND, state: State, instance: HINSTANCE) {
    close();
    let mut rows = Vec::new();
    if state.busy {
        rows.push(Row::Plain(Act::Stop));
        rows.push(Row::Line);
    }
    rows.extend([
        Row::Switch(Act::Live),
        Row::Switch(Act::Voice),
        Row::Model,
        Row::Switch(Act::Autostart),
        Row::Line,
        Row::Plain(Act::Pair),
        Row::Plain(Act::Hide),
        Row::Plain(Act::Quit),
    ]);
    // SAFETY: a popup window of our own class, and plain monitor queries.
    unsafe {
        let mut pt = POINT::default();
        let _ = GetCursorPos(&mut pt);
        let mon = MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST);
        let (mut dx, mut dy) = (96u32, 96u32);
        let _ = GetDpiForMonitor(mon, MDT_EFFECTIVE_DPI, &mut dx, &mut dy);
        let k = dx.max(96) as f32 / 96.0;
        let mut info = MONITORINFO {
            cbSize: size_of::<MONITORINFO>() as u32,
            ..Default::default()
        };
        let _ = GetMonitorInfoW(mon, &mut info);
        let (w, h) = size(&rows, k);
        let m = (MARGIN * k) as i32;
        // The panel's corner at the pointer, kept on the screen.
        let wa = info.rcWork;
        let mut x = pt.x - m + (4.0 * k) as i32;
        let mut y = pt.y - m + (4.0 * k) as i32;
        if x + w as i32 - m > wa.right {
            x = pt.x - w as i32 + m;
        }
        if y + h as i32 - m > wa.bottom {
            y = pt.y - h as i32 + m;
        }
        x = x.max(wa.left - m);
        y = y.max(wa.top - m);
        let Ok(hwnd) = CreateWindowExW(
            WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW,
            CLASS,
            w!("Echo menu"),
            WS_POPUP,
            x,
            y,
            0,
            0,
            Some(owner),
            None,
            Some(instance),
            None,
        ) else {
            return;
        };
        if std::env::var("ECHO_BAR_IN_CAPTURE").as_deref() != Ok("1") {
            let _ = SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE);
        }
        let front = GetForegroundWindow();
        MENU.with(|c| {
            *c.borrow_mut() = Some(Menu {
                hwnd,
                owner,
                front,
                state,
                rows,
                hover: None,
                k,
                pos: (x, y),
                hits: Vec::new(),
                surface: None,
                tracking: false,
            })
        });
        paint_now();
        let _ = ShowWindow(hwnd, SW_SHOW);
        let _ = SetForegroundWindow(hwnd);
        // Closes on a click anywhere else, even if Windows kept the focus
        // elsewhere.
        SetTimer(Some(hwnd), T_WATCH, 40, None);
    }
}

pub fn close() {
    let m = MENU.with(|c| c.borrow_mut().take());
    if let Some(m) = m {
        // SAFETY: our own window; hand the keyboard back to where it was.
        unsafe {
            let fg = GetForegroundWindow();
            let _ = DestroyWindow(m.hwnd);
            if (fg == m.hwnd || fg == m.owner)
                && !m.front.is_invalid()
                && m.front != m.owner
                && IsWindow(Some(m.front)).as_bool()
            {
                let _ = SetForegroundWindow(m.front);
            }
        }
    }
}

fn size(rows: &[Row], k: f32) -> (f32, f32) {
    let h: f32 = rows
        .iter()
        .map(|r| if *r == Row::Line { 9.0 } else { ROW })
        .sum::<f32>()
        + 2.0 * PAD;
    ((W + 2.0 * MARGIN) * k, (h + 2.0 * MARGIN) * k)
}

fn white(a: f32) -> Rgba {
    Rgba::hex(0xFFFFFF, a)
}

fn accent(pen: &Pen, p: &Palette, x0: f32, x1: f32) -> Option<windows::Win32::Graphics::Direct2D::ID2D1Brush> {
    pen.linear(
        paint::v(x0, 0.0),
        paint::v(x1, 0.0),
        &[(0.0, p.canopy_hi), (0.52, p.canopy), (1.0, p.canopy_deep)],
    )
}

fn draw(m: &Menu, pen: &Pen) -> Result<Vec<(Hot, (f32, f32, f32, f32))>, String> {
    let p = Palette::new(true);
    let k = m.k;
    let mg = MARGIN * k;
    let (w, h) = size(&m.rows, k);
    let (pw, ph) = (w - 2.0 * mg, h - 2.0 * mg);
    let rad = 14.0 * k;
    pen.shadow(mg, mg, pw, ph, rad, k);
    pen.round_rect(mg, mg, pw, ph, rad, pen.solid(Rgba::hex(0x17181E, 1.0)));
    pen.round_rect_line(mg, mg, pw, ph, rad, white(0.10), k);
    let mut hits = Vec::new();
    let mut y = mg + PAD * k;
    let x = mg + PAD * k;
    let rw = pw - 2.0 * PAD * k;
    for (i, row) in m.rows.iter().enumerate() {
        if *row == Row::Line {
            pen.line(
                paint::v(x + 8.0 * k, y + 4.5 * k),
                paint::v(x + rw - 8.0 * k, y + 4.5 * k),
                white(0.08),
                k,
            );
            y += 9.0 * k;
            continue;
        }
        let rh = ROW * k;
        let hot = m.hover == Some(Hot::Row(i));
        let (act, danger) = match row {
            Row::Plain(a) | Row::Switch(a) => (*a, *a == Act::Stop),
            _ => (Act::Haiku, false),
        };
        if *row != Row::Model {
            hits.push((Hot::Row(i), (x, y, rw, rh)));
            if hot {
                let bg = if danger { p.cutaway.alpha(0.22) } else { white(0.07) };
                pen.round_rect(x, y, rw, rh, 9.0 * k, pen.solid(bg));
            }
        }
        let (text, hint) = label(act, &m.state);
        let ink = if danger { Rgba::hex(0xFF7B94, 1.0) } else { white(0.92) };
        let t = paint::text(text, 13.5 * k, 500, rw, false)?;
        pen.text(&t, x + 12.0 * k, y + (rh - t.height) / 2.0, pen.solid(ink));
        let right = x + rw - 12.0 * k;
        match row {
            Row::Switch(a) => {
                let on = is_on(*a, &m.state);
                let (sw, sh) = (34.0 * k, 20.0 * k);
                let (sx, sy) = (right - sw, y + (rh - sh) / 2.0);
                if on {
                    pen.round_rect(sx, sy, sw, sh, sh / 2.0, accent(pen, &p, sx, sx + sw));
                } else {
                    pen.round_rect(sx, sy, sw, sh, sh / 2.0, pen.solid(white(0.16)));
                }
                let kx = if on { sx + sw - sh / 2.0 } else { sx + sh / 2.0 };
                pen.circle(kx, sy + sh / 2.0, sh / 2.0 - 2.5 * k, pen.solid(white(1.0)));
                if let Some(hint) = hint {
                    let ht = paint::text(hint, 11.5 * k, 400, rw, false)?;
                    pen.text(
                        &ht,
                        sx - 10.0 * k - ht.width,
                        y + (rh - ht.height) / 2.0,
                        pen.solid(white(0.38)),
                    );
                }
            }
            Row::Plain(_) => {
                if let Some(hint) = hint.filter(|h| !h.is_empty()) {
                    let ht = paint::text(hint, 11.5 * k, 400, rw, false)?;
                    pen.text(
                        &ht,
                        right - ht.width,
                        y + (rh - ht.height) / 2.0,
                        pen.solid(white(0.38)),
                    );
                }
            }
            Row::Model => {
                // Two choices in a track; the chosen one lit.
                let (cw, ch) = (124.0 * k, 26.0 * k);
                let (cx, cy) = (right - cw + 4.0 * k, y + (rh - ch) / 2.0);
                pen.round_rect(cx, cy, cw, ch, ch / 2.0, pen.solid(white(0.08)));
                for (j, (name, hot_id, chosen)) in
                    [("Haiku", Hot::Haiku, !m.state.luna), ("Luna", Hot::Luna, m.state.luna)]
                        .into_iter()
                        .enumerate()
                {
                    let seg = (
                        cx + 2.0 * k + j as f32 * (cw - 4.0 * k) / 2.0,
                        cy + 2.0 * k,
                        (cw - 4.0 * k) / 2.0,
                        ch - 4.0 * k,
                    );
                    hits.push((hot_id, seg));
                    if chosen {
                        pen.round_rect(
                            seg.0,
                            seg.1,
                            seg.2,
                            seg.3,
                            seg.3 / 2.0,
                            accent(pen, &p, seg.0, seg.0 + seg.2),
                        );
                    } else if m.hover == Some(hot_id) {
                        pen.round_rect(seg.0, seg.1, seg.2, seg.3, seg.3 / 2.0, pen.solid(white(0.08)));
                    }
                    let nt = paint::text(name, 12.0 * k, 600, seg.2, false)?;
                    let a = if chosen { 1.0 } else { 0.6 };
                    pen.text(
                        &nt,
                        seg.0 + (seg.2 - nt.width) / 2.0,
                        seg.1 + (seg.3 - nt.height) / 2.0,
                        pen.solid(white(a)),
                    );
                }
            }
            Row::Line => {}
        }
        y += rh;
    }
    Ok(hits)
}

fn paint_now() {
    MENU.with(|c| {
        let mut g = c.borrow_mut();
        let Some(m) = g.as_mut() else { return };
        let (w, h) = size(&m.rows, m.k);
        let (wi, hi) = (w.ceil() as i32, h.ceil() as i32);
        let mut s = match m.surface.take() {
            Some((sw, sh, s)) if (sw, sh) == (wi, hi) => s,
            _ => match Surface::new_software(wi, hi) {
                Ok(s) => s,
                Err(_) => return,
            },
        };
        let mut hits = Vec::new();
        let drawn = s.draw(|pen| {
            hits = draw(m, pen)?;
            Ok(())
        });
        if drawn.is_ok() {
            m.hits = hits;
            let _ = s.present(m.hwnd, m.pos.0, m.pos.1, 1.0);
        }
        m.surface = Some((wi, hi, s));
    });
}

fn hot_at(m: &Menu, x: f32, y: f32) -> Option<Hot> {
    m.hits
        .iter()
        .find(|(_, (rx, ry, rw, rh))| x >= *rx && x < rx + rw && y >= *ry && y < ry + rh)
        .map(|(h, _)| *h)
}

fn choose(hot: Hot) {
    let picked = MENU.with(|c| {
        let mut g = c.borrow_mut();
        let m = g.as_mut()?;
        let act = match hot {
            Hot::Haiku => Act::Haiku,
            Hot::Luna => Act::Luna,
            Hot::Row(i) => match m.rows.get(i)? {
                Row::Plain(a) | Row::Switch(a) => *a,
                _ => return None,
            },
        };
        // Switches flip in place and the menu stays; the rest close it.
        let stay = match act {
            Act::Live => {
                m.state.live = !m.state.live;
                true
            }
            Act::Voice => {
                m.state.voice = !m.state.voice;
                true
            }
            Act::Autostart => {
                m.state.autostart = !m.state.autostart;
                true
            }
            Act::Haiku | Act::Luna => {
                m.state.luna = act == Act::Luna;
                true
            }
            _ => false,
        };
        Some((m.owner, act, stay))
    });
    let Some((owner, act, stay)) = picked else { return };
    if stay {
        paint_now();
    } else {
        close();
    }
    // SAFETY: a message to the bar's window.
    unsafe {
        let _ = PostMessageW(Some(owner), WM_MENU, WPARAM(act as usize), LPARAM(0));
    }
}

fn injected() -> bool {
    // SAFETY: reads the extra info of this thread's last input message.
    unsafe { GetMessageExtraInfo() }.0 as i64 == EVENT_TAG
}

unsafe extern "system" fn wndproc(hwnd: HWND, msg: u32, wparam: WPARAM, lparam: LPARAM) -> LRESULT {
    let xy = || {
        (
            (lparam.0 & 0xffff) as i16 as f32,
            ((lparam.0 >> 16) & 0xffff) as i16 as f32,
        )
    };
    match msg {
        WM_MOUSEMOVE => {
            let (x, y) = xy();
            let changed = MENU.with(|c| {
                let mut g = c.borrow_mut();
                let m = g.as_mut()?;
                if !m.tracking {
                    let mut t = TRACKMOUSEEVENT {
                        cbSize: size_of::<TRACKMOUSEEVENT>() as u32,
                        dwFlags: TME_LEAVE,
                        hwndTrack: hwnd,
                        dwHoverTime: 0,
                    };
                    // SAFETY: asks for WM_MOUSELEAVE on our window.
                    let _ = unsafe { TrackMouseEvent(&mut t) };
                    m.tracking = true;
                }
                let h = hot_at(m, x, y);
                (h != m.hover).then(|| m.hover = h)
            });
            if changed.is_some() {
                paint_now();
            }
            LRESULT(0)
        }
        WM_MOUSELEAVE => {
            MENU.with(|c| {
                if let Some(m) = c.borrow_mut().as_mut() {
                    m.hover = None;
                    m.tracking = false;
                }
            });
            paint_now();
            LRESULT(0)
        }
        WM_LBUTTONUP => {
            if !injected() {
                let (x, y) = xy();
                let hot = MENU.with(|c| c.borrow().as_ref().and_then(|m| hot_at(m, x, y)));
                match hot {
                    Some(h) => choose(h),
                    None => {
                        // The shadow around the panel: a click outside.
                        let inside = MENU.with(|c| {
                            c.borrow().as_ref().is_some_and(|m| {
                                let (w, h) = size(&m.rows, m.k);
                                let mg = MARGIN * m.k;
                                x >= mg && y >= mg && x < w - mg && y < h - mg
                            })
                        });
                        if !inside {
                            close();
                        }
                    }
                }
            }
            LRESULT(0)
        }
        WM_KEYDOWN => {
            let vk = wparam.0 as u16;
            if vk == VK_ESCAPE.0 {
                close();
            } else if vk == VK_UP.0 || vk == VK_DOWN.0 {
                MENU.with(|c| {
                    if let Some(m) = c.borrow_mut().as_mut() {
                        let rows: Vec<usize> = (0..m.rows.len())
                            .filter(|i| matches!(m.rows[*i], Row::Plain(_) | Row::Switch(_)))
                            .collect();
                        let cur = match m.hover {
                            Some(Hot::Row(i)) => rows.iter().position(|r| *r == i),
                            _ => None,
                        };
                        let next = match (cur, vk == VK_DOWN.0) {
                            (None, true) => 0,
                            (None, false) => rows.len() - 1,
                            (Some(p), true) => (p + 1) % rows.len(),
                            (Some(p), false) => (p + rows.len() - 1) % rows.len(),
                        };
                        m.hover = Some(Hot::Row(rows[next]));
                    }
                });
                paint_now();
            } else if vk == VK_RETURN.0 {
                let hot = MENU.with(|c| c.borrow().as_ref().and_then(|m| m.hover));
                if let Some(h) = hot {
                    choose(h);
                }
            }
            LRESULT(0)
        }
        WM_ACTIVATE => {
            if (wparam.0 & 0xffff) as u32 == WA_INACTIVE {
                close();
            }
            LRESULT(0)
        }
        WM_TIMER => {
            // A press anywhere outside the panel closes it.
            // SAFETY: reads the pointer and the mouse buttons.
            let outside_press = unsafe {
                let down = GetAsyncKeyState(VK_LBUTTON.0 as i32) < 0 || GetAsyncKeyState(VK_RBUTTON.0 as i32) < 0;
                let mut pt = POINT::default();
                let _ = GetCursorPos(&mut pt);
                down && MENU.with(|c| {
                    c.borrow().as_ref().is_some_and(|m| {
                        let (w, h) = size(&m.rows, m.k);
                        let mg = (MARGIN * m.k) as i32;
                        let (x, y) = (pt.x - m.pos.0, pt.y - m.pos.1);
                        !(x >= mg && y >= mg && x < w as i32 - mg && y < h as i32 - mg)
                    })
                })
            };
            if outside_press {
                close();
            }
            LRESULT(0)
        }
        WM_DESTROY => {
            // SAFETY: our own timer.
            unsafe {
                let _ = KillTimer(Some(hwnd), T_WATCH);
            }
            LRESULT(0)
        }
        // SAFETY: default handling for everything else.
        _ => unsafe { DefWindowProcW(hwnd, msg, wparam, lparam) },
    }
}
