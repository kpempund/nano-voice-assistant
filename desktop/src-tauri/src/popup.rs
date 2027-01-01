//! The small window that shows Nano while the user is in another app.
//!
//! It is shown, hidden and made click-through with Win32 calls of our own. tao's `show` activates a
//! window made with `focused(false)`, and any flag change through tao (click-through is one) hides a
//! window that tao did not show itself.

use std::sync::Mutex;

use tauri::webview::{NewWindowResponse, PermissionResponse};
use tauri::{App, AppHandle, Manager, State, WebviewUrl, WebviewWindowBuilder};
use windows::Win32::Foundation::{HWND, LPARAM, LRESULT, WPARAM};
use windows::Win32::UI::Shell::{DefSubclassProc, SetWindowSubclass};
use windows::Win32::UI::WindowsAndMessaging::{
    GetWindowLongPtrW, SetWindowLongPtrW, SetWindowPos, ShowWindow, GWL_EXSTYLE, GWL_STYLE,
    HWND_TOPMOST, SWP_FRAMECHANGED, SWP_NOACTIVATE, SWP_SHOWWINDOW, SW_HIDE, WM_NCACTIVATE,
    WS_CAPTION, WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_MAXIMIZEBOX, WS_MINIMIZEBOX, WS_POPUP,
    WS_SYSMENU, WS_THICKFRAME,
};

const LABEL: &str = "popup";
// Logical pixels.
const WIDTH: f64 = 400.0;
const GAP: f64 = 16.0;

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Rect {
    pub x: i32,
    pub y: i32,
    pub w: i32,
    pub h: i32,
}

/// The work area and scale of the monitor the popup is on, while it is shown.
#[derive(Default)]
pub struct Shown(Mutex<Option<(Rect, f64)>>);

/// Where the card goes, in physical pixels. `height` is the card's, in logical pixels.
fn popup_rect(work: Rect, scale: f64, height: f64) -> Rect {
    let physical = |logical: f64| (logical * scale).round() as i32;
    let w = physical(WIDTH);
    let h = physical(height).min(tallest(work));
    Rect {
        x: work.x + (work.w - w) / 2,
        y: work.y + work.h - physical(GAP) - h,
        w,
        h,
    }
}

fn tallest(work: Rect) -> i32 {
    work.h * 7 / 10
}

/// The window is larger than the card above and below, so the card's shadow is not cut.
fn window_rect(card: Rect, scale: f64) -> Rect {
    let room = (GAP * scale).round() as i32;
    Rect {
        y: card.y - room,
        h: card.h + 2 * room,
        ..card
    }
}

pub fn build(app: &App) -> tauri::Result<()> {
    let window = WebviewWindowBuilder::new(app, LABEL, WebviewUrl::App("popup.html".into()))
        .title("Nano")
        .inner_size(WIDTH, 100.0)
        .visible(false)
        .transparent(true)
        .decorations(false)
        .shadow(false)
        .resizable(false)
        .always_on_top(true)
        .skip_taskbar(true)
        .focusable(false)
        .focused(false)
        .content_protected(true)
        .additional_browser_args(crate::BROWSER_ARGS)
        .on_permission_request(|_, _| PermissionResponse::Deny)
        .on_navigation(|url| crate::is_app_url(url, cfg!(debug_assertions)))
        .on_new_window(|_, _| NewWindowResponse::Deny)
        .build()?;
    let hwnd = HWND(window.hwnd()?.0 as _);
    remove_frame(hwnd);
    // Fails only for a window that is gone or belongs to another thread.
    let _ = unsafe { SetWindowSubclass(hwnd, Some(no_title_bar), 1, 0) };
    Ok(())
}

/// When the window becomes active or inactive (a click on the card does it), Windows paints a
/// title bar behind the transparent page, even without the styles of one. An `lparam` of -1 asks
/// it to change the state and paint nothing.
unsafe extern "system" fn no_title_bar(
    hwnd: HWND,
    msg: u32,
    wparam: WPARAM,
    lparam: LPARAM,
    _id: usize,
    _data: usize,
) -> LRESULT {
    let lparam = if msg == WM_NCACTIVATE {
        LPARAM(-1)
    } else {
        lparam
    };
    unsafe { DefSubclassProc(hwnd, msg, wparam, lparam) }
}

/// `decorations(false)` only hides the title bar and leaves the window the styles of one.
fn remove_frame(hwnd: HWND) {
    let frame = WS_CAPTION | WS_THICKFRAME | WS_SYSMENU | WS_MINIMIZEBOX | WS_MAXIMIZEBOX;
    unsafe {
        let style = GetWindowLongPtrW(hwnd, GWL_STYLE);
        let bare = style & !(frame.0 as isize) | WS_POPUP.0 as isize;
        SetWindowLongPtrW(hwnd, GWL_STYLE, bare);
    }
}

/// Places and shows the popup, and answers how tall the card may be, in logical pixels.
#[tauri::command]
pub fn popup_layout(
    app: AppHandle,
    shown: State<Shown>,
    height: f64,
    interactive: bool,
) -> Result<f64, String> {
    let hwnd = window_handle(&app)?;
    let (work, scale) = {
        let mut shown = shown.0.lock().map_err(|e| e.to_string())?;
        // Chosen when it appears: a card must not jump after the mouse to another screen.
        match *shown {
            Some(monitor) => monitor,
            None => *shown.insert(monitor_under_mouse(&app)?),
        }
    };
    set_click_through(hwnd, !interactive);
    show_at(hwnd, window_rect(popup_rect(work, scale, height), scale))?;
    Ok(f64::from(tallest(work)) / scale)
}

#[tauri::command]
pub fn popup_hide(app: AppHandle, shown: State<Shown>) -> Result<(), String> {
    let hwnd = window_handle(&app)?;
    *shown.0.lock().map_err(|e| e.to_string())? = None;
    // Fails only for a window that is gone.
    let _ = unsafe { ShowWindow(hwnd, SW_HIDE) };
    Ok(())
}

fn window_handle(app: &AppHandle) -> Result<HWND, String> {
    let window = app.get_webview_window(LABEL).ok_or("no popup window")?;
    let hwnd = window.hwnd().map_err(|e| e.to_string())?;
    // Tauri's HWND comes from another version of the windows crate.
    Ok(HWND(hwnd.0 as _))
}

fn monitor_under_mouse(app: &AppHandle) -> Result<(Rect, f64), String> {
    let mouse = app.cursor_position().map_err(|e| e.to_string())?;
    let monitor = app
        .monitor_from_point(mouse.x, mouse.y)
        .and_then(|found| match found {
            Some(monitor) => Ok(Some(monitor)),
            None => app.primary_monitor(),
        })
        .map_err(|e| e.to_string())?
        .ok_or("no monitor")?;
    let area = monitor.work_area();
    let work = Rect {
        x: area.position.x,
        y: area.position.y,
        w: area.size.width as i32,
        h: area.size.height as i32,
    };
    Ok((work, monitor.scale_factor()))
}

fn set_click_through(hwnd: HWND, through: bool) {
    let bits = (WS_EX_TRANSPARENT.0 | WS_EX_LAYERED.0) as isize;
    unsafe {
        let style = GetWindowLongPtrW(hwnd, GWL_EXSTYLE);
        let new = if through { style | bits } else { style & !bits };
        if new != style {
            SetWindowLongPtrW(hwnd, GWL_EXSTYLE, new);
        }
    }
}

fn show_at(hwnd: HWND, at: Rect) -> Result<(), String> {
    let place = |flags| unsafe {
        SetWindowPos(hwnd, Some(HWND_TOPMOST), at.x, at.y, at.w, at.h, flags)
            .map_err(|e| e.to_string())
    };
    // Moved before it is shown: going to a monitor with another scale makes tao resize the window,
    // and it must neither flash at the old place nor keep that size.
    place(SWP_NOACTIVATE | SWP_FRAMECHANGED)?;
    place(SWP_NOACTIVATE | SWP_SHOWWINDOW)
}

#[cfg(test)]
mod tests {
    use super::*;

    const WORK: Rect = Rect {
        x: 1920,
        y: 0,
        w: 1920,
        h: 1032,
    };

    #[test]
    fn sits_above_the_taskbar_in_the_middle() {
        assert_eq!(
            popup_rect(WORK, 1.0, 52.0),
            Rect {
                x: 1920 + 760,
                y: 1032 - 16 - 52,
                w: 400,
                h: 52
            }
        );
        assert_eq!(
            popup_rect(WORK, 1.5, 52.0),
            Rect {
                x: 1920 + 660,
                y: 1032 - 24 - 78,
                w: 600,
                h: 78
            }
        );
    }

    #[test]
    fn a_long_card_stops_at_seven_tenths_of_the_screen() {
        assert_eq!(popup_rect(WORK, 1.0, 5000.0).h, 722);
    }

    #[test]
    fn the_window_has_room_for_the_shadow_and_ends_at_the_taskbar() {
        let window = window_rect(popup_rect(WORK, 1.5, 52.0), 1.5);
        assert_eq!(window.y + window.h, WORK.h);
        assert_eq!(window.h, 78 + 48);
    }
}
