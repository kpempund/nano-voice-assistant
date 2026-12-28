// Keeps Esc away from Windows while a key is held: with Ctrl down, Esc opens Start.

use std::cell::Cell;
use std::time::Duration;

use windows::Win32::Foundation::{LPARAM, LRESULT, WPARAM};
use windows::Win32::UI::Input::KeyboardAndMouse::VK_ESCAPE;
use windows::Win32::UI::WindowsAndMessaging::{
    CallNextHookEx, DispatchMessageW, MsgWaitForMultipleObjects, PeekMessageW, SetWindowsHookExW,
    UnhookWindowsHookEx, HC_ACTION, HHOOK, KBDLLHOOKSTRUCT, LLKHF_UP, MSG, PM_REMOVE, QS_ALLINPUT,
    WH_KEYBOARD_LL,
};

use crate::log;

#[derive(Clone, Copy, Default)]
struct Esc {
    pressed: bool,
    held: bool,
}

impl Esc {
    // True when Windows must not see the event. A key-up is kept back only if its key-down was.
    fn swallows(&mut self, up: bool) -> bool {
        if up {
            std::mem::take(&mut self.held)
        } else {
            self.pressed = true;
            self.held = true;
            true
        }
    }
}

thread_local! {
    // Windows calls the hook on the thread that installed it.
    static ESC: Cell<Esc> = Cell::default();
}

pub struct EscHook(HHOOK);

impl EscHook {
    // The hook only runs while this thread is in `pump`.
    pub fn install() -> windows::core::Result<EscHook> {
        ESC.set(Esc::default());
        unsafe { SetWindowsHookExW(WH_KEYBOARD_LL, Some(on_key), None, 0) }.map(EscHook)
    }

    pub fn pressed(&self) -> bool {
        ESC.get().pressed
    }

    pub fn held(&self) -> bool {
        ESC.get().held
    }
}

impl Drop for EscHook {
    fn drop(&mut self) {
        if let Err(error) = unsafe { UnhookWindowsHookEx(self.0) } {
            log::error(format!("could not remove the Esc hook: {error}"));
        }
    }
}

// Not a sleep: every key on the PC would wait for it to end before reaching its app.
pub fn pump(timeout: Duration) {
    let mut message = MSG::default();
    unsafe {
        MsgWaitForMultipleObjects(None, false, timeout.as_millis() as u32, QS_ALLINPUT);
        while PeekMessageW(&mut message, None, 0, 0, PM_REMOVE).as_bool() {
            DispatchMessageW(&message);
        }
    }
}

unsafe extern "system" fn on_key(code: i32, wparam: WPARAM, lparam: LPARAM) -> LRESULT {
    if code == HC_ACTION as i32 {
        // For HC_ACTION, lparam points to the event.
        let key = unsafe { &*(lparam.0 as *const KBDLLHOOKSTRUCT) };
        if key.vkCode == u32::from(VK_ESCAPE.0) {
            let mut esc = ESC.get();
            let swallow = esc.swallows(key.flags.0 & LLKHF_UP.0 != 0);
            ESC.set(esc);
            if swallow {
                return LRESULT(1);
            }
        }
    }
    unsafe { CallNextHookEx(None, code, wparam, lparam) }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_swallowed_esc_stays_swallowed_until_it_is_up() {
        let mut esc = Esc::default();
        assert!(esc.swallows(false));
        assert!(esc.swallows(false));
        assert!(esc.held);
        assert!(esc.swallows(true));
        assert!(!esc.held);
        assert!(esc.pressed, "a tap between two looks is still seen");
    }

    #[test]
    fn an_esc_that_went_down_before_the_hold_gets_its_key_up() {
        assert!(!Esc::default().swallows(true));
    }
}
