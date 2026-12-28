use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

use tauri::{AppHandle, Emitter, State};
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut, ShortcutState};
use windows::Win32::UI::Input::KeyboardAndMouse::{
    GetAsyncKeyState, VIRTUAL_KEY, VK_CONTROL, VK_DELETE, VK_DOWN, VK_END, VK_ESCAPE, VK_F1,
    VK_HOME, VK_INSERT, VK_LEFT, VK_LWIN, VK_MENU, VK_NEXT, VK_NUMPAD0, VK_OEM_1, VK_OEM_2,
    VK_OEM_3, VK_OEM_4, VK_OEM_5, VK_OEM_6, VK_OEM_7, VK_OEM_COMMA, VK_OEM_MINUS, VK_OEM_PERIOD,
    VK_OEM_PLUS, VK_PRIOR, VK_RETURN, VK_RIGHT, VK_RWIN, VK_SHIFT, VK_SPACE, VK_TAB, VK_UP,
};

use crate::esc_hook::{self, EscHook};
use crate::log;

const POLL: Duration = Duration::from_millis(10);
const ESC_UP_LIMIT: Duration = Duration::from_secs(5);

// The names are KeyboardEvent.code values, which is what Settings stores.
const NAMED: &[(&str, VIRTUAL_KEY)] = &[
    ("Space", VK_SPACE),
    ("Backquote", VK_OEM_3),
    ("Backslash", VK_OEM_5),
    ("BracketLeft", VK_OEM_4),
    ("BracketRight", VK_OEM_6),
    ("Comma", VK_OEM_COMMA),
    ("Period", VK_OEM_PERIOD),
    ("Slash", VK_OEM_2),
    ("Semicolon", VK_OEM_1),
    ("Quote", VK_OEM_7),
    ("Minus", VK_OEM_MINUS),
    ("Equal", VK_OEM_PLUS),
    ("Enter", VK_RETURN),
    ("Tab", VK_TAB),
    ("Insert", VK_INSERT),
    ("Delete", VK_DELETE),
    ("Home", VK_HOME),
    ("End", VK_END),
    ("PageUp", VK_PRIOR),
    ("PageDown", VK_NEXT),
    ("ArrowUp", VK_UP),
    ("ArrowDown", VK_DOWN),
    ("ArrowLeft", VK_LEFT),
    ("ArrowRight", VK_RIGHT),
];

fn find_key(text: &str) -> Option<(Code, u16)> {
    let named = NAMED.iter().map(|&(name, vk)| (name.to_string(), vk.0));
    let letters = ('A'..='Z').map(|c| (format!("Key{c}"), c as u16));
    let digits = (0..10).map(|i| (format!("Digit{i}"), u16::from(b'0') + i));
    let numpad = (0..10).map(|i| (format!("Numpad{i}"), VK_NUMPAD0.0 + i));
    let function = (1..=24).map(|i| (format!("F{i}"), VK_F1.0 + i - 1));
    let (name, vk) = named
        .chain(letters)
        .chain(digits)
        .chain(numpad)
        .chain(function)
        .find(|(name, _)| name.eq_ignore_ascii_case(text))?;
    Some((name.parse().ok()?, vk))
}

#[derive(Clone, Copy, Debug, PartialEq)]
struct Combo {
    ctrl: bool,
    alt: bool,
    shift: bool,
    meta: bool,
    code: Code,
    vk: u16,
}

impl Combo {
    // Accepts exactly what parseCombo in web/src/ptt/keys.ts accepts.
    fn parse(text: &str) -> Option<Combo> {
        if text.encode_utf16().count() > 32 {
            return None;
        }
        let (mut ctrl, mut alt, mut shift, mut meta) = (false, false, false, false);
        let mut key = None;
        for part in text.split('+').map(str::trim) {
            match part.to_ascii_lowercase().as_str() {
                "ctrl" | "control" => ctrl = true,
                "alt" | "option" => alt = true,
                "shift" => shift = true,
                "meta" | "cmd" | "win" => meta = true,
                _ if key.is_none() => key = Some(find_key(part)?),
                _ => return None,
            }
        }
        let (code, vk) = key?;
        Some(Combo {
            ctrl,
            alt,
            shift,
            meta,
            code,
            vk,
        })
    }

    /// Registered for every app, a key that types or moves would be lost to all of them.
    fn leaves_typing_alone(&self) -> bool {
        let function = (VK_F1.0..VK_F1.0 + 24).contains(&self.vk);
        self.ctrl || self.alt || self.meta || function
    }

    fn shortcut(&self) -> Shortcut {
        let mut mods = Modifiers::empty();
        mods.set(Modifiers::CONTROL, self.ctrl);
        mods.set(Modifiers::ALT, self.alt);
        mods.set(Modifiers::SHIFT, self.shift);
        mods.set(Modifiers::SUPER, self.meta);
        Shortcut::new(Some(mods), self.code)
    }

    fn read(&self, down: impl Fn(u16) -> bool) -> Keys {
        Keys {
            main: down(self.vk),
            mods: (!self.ctrl || down(VK_CONTROL.0))
                && (!self.alt || down(VK_MENU.0))
                && (!self.shift || down(VK_SHIFT.0))
                && (!self.meta || down(VK_LWIN.0) || down(VK_RWIN.0)),
            esc: down(VK_ESCAPE.0),
        }
    }
}

struct Keys {
    main: bool,
    mods: bool,
    esc: bool,
}

#[derive(Clone, Copy, Debug, PartialEq)]
enum Ptt {
    Press,
    Release,
    Cancel,
}

impl Ptt {
    fn name(self) -> &'static str {
        match self {
            Ptt::Press => "press",
            Ptt::Release => "release",
            Ptt::Cancel => "cancel",
        }
    }
}

struct Reading {
    keys: Keys,
    esc_held: bool,
}

fn after_press(k: Keys) -> Option<Ptt> {
    if k.esc {
        Some(Ptt::Cancel)
    } else if !k.main || !k.mods {
        Some(Ptt::Release)
    } else {
        None
    }
}

#[derive(Default)]
pub struct Hotkey {
    registered: Mutex<Option<Shortcut>>,
    /// The last one that another program had.
    refused: Mutex<Option<Shortcut>>,
    holding: Arc<AtomicBool>,
}

// Clears the flag however the watching thread ends, so the key cannot get stuck.
struct Holding(Arc<AtomicBool>);

impl Drop for Holding {
    fn drop(&mut self) {
        self.0.store(false, Ordering::SeqCst);
    }
}

#[tauri::command]
pub fn set_hotkey(app: AppHandle, state: State<Hotkey>, combo: String) -> Result<(), String> {
    let parsed = Combo::parse(&combo)
        .ok_or_else(|| format!("{combo} is not a key combination Nano can use"))?;
    if !parsed.leaves_typing_alone() {
        return Err(format!(
            "{combo} would stop working in your other apps. Add Ctrl or Alt, or use F1 to F24"
        ));
    }
    let shortcut = parsed.shortcut();
    let mut registered = state.registered.lock().map_err(|error| error.to_string())?;
    if *registered == Some(shortcut) {
        return Ok(());
    }

    let holding = state.holding.clone();
    app.global_shortcut()
        .on_shortcut(shortcut, move |app, _, event| {
            // Its Released watches only the main key, so `watch` finds the end of the hold.
            if event.state == ShortcutState::Pressed {
                let app = app.clone();
                watch(
                    &holding,
                    move || keyboard(parsed),
                    move |event| send(&app, event),
                    ESC_UP_LIMIT,
                );
            }
        })
        .map_err(|error| {
            // The page asks again every 30 s.
            if state
                .refused
                .lock()
                .is_ok_and(|mut last| last.replace(shortcut) != Some(shortcut))
            {
                log::error(format!("could not register {combo}: {error}"));
            }
            format!("{combo} is already used by another program")
        })?;

    if let Some(old) = registered.replace(shortcut) {
        if let Err(error) = app.global_shortcut().unregister(old) {
            log::error(format!("could not release the old key: {error}"));
        }
    }
    Ok(())
}

// Sends the press, then watches on a thread of its own for the end of the hold.
fn watch<R: FnMut() -> Reading>(
    holding: &Arc<AtomicBool>,
    keyboard: impl FnOnce() -> R + Send + 'static,
    send: impl Fn(Ptt) + Send + 'static,
    esc_up_limit: Duration,
) -> Option<JoinHandle<()>> {
    if holding.swap(true, Ordering::SeqCst) {
        return None;
    }
    let holding = Holding(holding.clone());
    send(Ptt::Press);
    Some(thread::spawn(move || {
        let _holding = holding;
        let mut read = keyboard();
        let end = loop {
            if let Some(end) = after_press(read().keys) {
                break end;
            }
        };
        send(end);
        // Unhooking with Esc still down would let its repeats reach Windows.
        let deadline = Instant::now() + esc_up_limit;
        while read().esc_held && Instant::now() < deadline {}
    }))
}

// Call on the watching thread: the Esc hook belongs to the thread that installs it.
fn keyboard(combo: Combo) -> impl FnMut() -> Reading {
    // Without the hook the hold still works, but Esc also reaches Windows.
    let hook = EscHook::install()
        .map_err(|error| log::error(format!("could not hook Esc: {error}")))
        .ok();
    move || {
        esc_hook::pump(POLL);
        let mut keys = combo.read(is_down);
        // A swallowed key never shows in GetAsyncKeyState.
        if let Some(hook) = &hook {
            keys.esc = hook.pressed();
        }
        Reading {
            keys,
            esc_held: hook.as_ref().is_some_and(EscHook::held),
        }
    }
}

fn is_down(vk: u16) -> bool {
    // The high bit, which makes the i16 negative, means the key is down now.
    unsafe { GetAsyncKeyState(vk.into()) < 0 }
}

fn send(app: &AppHandle, event: Ptt) {
    if let Err(error) = app.emit_to("main", "ptt", event.name()) {
        log::error(format!("could not send the key event: {error}"));
    }
}

#[cfg(test)]
mod tests {
    use std::sync::mpsc;

    use super::*;

    #[test]
    fn parses_what_settings_can_store() {
        assert_eq!(Combo::parse("Ctrl+Space").unwrap().vk, 0x20);
        assert_eq!(Combo::parse("Alt+KeyA").unwrap().vk, 0x41);
        assert_eq!(Combo::parse("F9").unwrap().vk, 0x78);
        assert!(Combo::parse("Meta+Numpad1").unwrap().meta);
        for bad in ["", "Ctrl", "Ctrl+", "Space+KeyA", "Ctrl+Nope"] {
            assert!(Combo::parse(bad).is_none(), "{bad}");
        }
    }

    // The same rules as parseCombo in web/src/ptt/keys.ts.
    #[test]
    fn reads_text_the_way_the_page_does() {
        let combo = Combo::parse(" control +OPTION+shift+cmd+ keya").unwrap();
        assert!(combo.ctrl && combo.alt && combo.shift && combo.meta);
        assert_eq!(combo, Combo::parse("Ctrl+Alt+Shift+Win+KeyA").unwrap());
        for bad in ["Escape", "Ctrl+Escape", "F0", "F01", "F25", "Ctrl+A"] {
            assert!(Combo::parse(bad).is_none(), "{bad}");
        }
        assert!(Combo::parse(&format!("{}F9", "Ctrl+".repeat(6))).is_some());
        assert!(Combo::parse(&format!("{}F9", "Ctrl+".repeat(7))).is_none());
    }

    #[test]
    fn every_key_the_page_accepts_can_be_registered() {
        let mut names: Vec<String> = "Space Backquote Backslash BracketLeft BracketRight Comma \
            Period Slash Semicolon Quote Minus Equal Enter Tab Insert Delete Home End PageUp \
            PageDown ArrowUp ArrowDown ArrowLeft ArrowRight"
            .split_whitespace()
            .map(String::from)
            .collect();
        names.extend(('A'..='Z').map(|c| format!("Key{c}")));
        names.extend((0..10).flat_map(|i| [format!("Digit{i}"), format!("Numpad{i}")]));
        names.extend((1..=24).map(|i| format!("F{i}")));

        for name in names {
            let combo = Combo::parse(&name).unwrap_or_else(|| panic!("{name}"));
            assert_eq!(combo.shortcut().key.to_string(), name);
            assert_ne!(combo.vk, 0, "{name}");
        }
    }

    #[test]
    fn a_key_other_apps_need_is_not_taken_from_them() {
        let ok = |text: &str| Combo::parse(text).unwrap().leaves_typing_alone();
        assert!(["Ctrl+Space", "Alt+KeyA", "Meta+KeyN", "F9", "Shift+F24"]
            .into_iter()
            .all(ok));
        assert!(!["Space", "KeyA", "Shift+KeyA", "Enter"].into_iter().any(ok));
    }

    #[test]
    fn the_shortcut_has_the_modifiers_of_the_combination() {
        let shortcut = Combo::parse("Ctrl+Meta+F1").unwrap().shortcut();
        assert!(shortcut.matches(Modifiers::CONTROL | Modifiers::SUPER, Code::F1));
    }

    #[test]
    fn a_hold_ends_when_any_key_of_it_is_up() {
        let k = |main, mods, esc| after_press(Keys { main, mods, esc });
        assert_eq!(k(true, true, false), None);
        assert_eq!(k(false, true, false), Some(Ptt::Release));
        assert_eq!(k(true, false, false), Some(Ptt::Release));
        assert_eq!(k(true, true, true), Some(Ptt::Cancel));
    }

    #[test]
    fn mods_means_every_modifier_of_the_combination_is_down() {
        let mods = |text: &str, down: &[u16]| {
            Combo::parse(text)
                .unwrap()
                .read(|vk| down.contains(&vk))
                .mods
        };
        assert!(mods("F9", &[]));
        assert!(mods("Ctrl+Alt+Shift+F9", &[0x11, 0x12, 0x10]));
        assert!(!mods("Ctrl+Shift+F9", &[0x11]));
        assert!(mods("Meta+F9", &[0x5B]));
        assert!(mods("Meta+F9", &[0x5C]));
        assert!(!mods("Meta+F9", &[]));
    }

    fn reading(main: bool, esc: bool, esc_held: bool) -> Reading {
        let keys = Keys {
            main,
            mods: true,
            esc,
        };
        Reading { keys, esc_held }
    }

    // Runs one hold on made-up readings and returns what was sent and how many were left.
    fn run_hold(readings: Vec<Reading>) -> (Vec<Ptt>, usize) {
        let holding = Arc::new(AtomicBool::new(false));
        let (sent, events) = mpsc::channel();
        let (left, remaining) = mpsc::channel();
        let flag = holding.clone();
        let mut readings = readings.into_iter();
        let keyboard = move || {
            move || {
                assert!(flag.load(Ordering::SeqCst));
                let next = readings.next().expect("read past the end");
                left.send(readings.len()).unwrap();
                next
            }
        };
        let send = move |event| sent.send(event).unwrap();
        let thread = watch(&holding, keyboard, send, ESC_UP_LIMIT).unwrap();
        thread.join().unwrap();
        assert!(!holding.load(Ordering::SeqCst));
        (events.iter().collect(), remaining.iter().last().unwrap())
    }

    #[test]
    fn a_hold_sends_the_press_and_then_its_end() {
        let (sent, left) = run_hold(vec![
            reading(true, false, false),
            reading(false, false, false),
            reading(false, false, false),
        ]);
        assert_eq!(sent, [Ptt::Press, Ptt::Release]);
        assert_eq!(left, 0);
    }

    #[test]
    fn after_a_cancel_the_watch_goes_on_until_esc_is_up() {
        let (sent, left) = run_hold(vec![
            reading(true, true, true),
            reading(true, true, true),
            reading(true, true, true),
            reading(true, true, false),
        ]);
        assert_eq!(sent, [Ptt::Press, Ptt::Cancel]);
        assert_eq!(left, 0);
    }

    #[test]
    fn an_esc_that_never_comes_up_does_not_keep_the_watch_alive() {
        let holding = Arc::new(AtomicBool::new(false));
        let keyboard = || || reading(true, true, true);
        let limit = Duration::from_millis(20);
        watch(&holding, keyboard, |_| {}, limit)
            .unwrap()
            .join()
            .unwrap();
        assert!(!holding.load(Ordering::SeqCst));
    }

    #[test]
    fn a_press_during_a_hold_is_ignored() {
        let holding = Arc::new(AtomicBool::new(true));
        let keyboard = || || reading(false, false, false);
        let send = |_| panic!("nothing to send");
        assert!(watch(&holding, keyboard, send, ESC_UP_LIMIT).is_none());
    }
}
