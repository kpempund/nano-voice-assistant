//! Nano's own errors, kept in a file because a release build has no console.

use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::OnceLock;

use windows::Win32::System::SystemInformation::GetLocalTime;

const LIMIT: u64 = 1024 * 1024;

static FILE: OnceLock<PathBuf> = OnceLock::new();

pub fn init(logs: &Path) {
    let file = logs.join("nano.log");
    if let Err(problem) = fs::create_dir_all(logs) {
        eprintln!("could not create {}: {problem}", logs.display());
    }
    rotate(&file);
    let _ = FILE.set(file);
}

/// Never pass it a transcript, a key or anything else from `.env`.
pub fn error(message: impl AsRef<str>) {
    let message = message.as_ref();
    eprintln!("{message}");
    let Some(file) = FILE.get() else {
        return;
    };
    let t = unsafe { GetLocalTime() };
    if let Ok(mut file) = OpenOptions::new().append(true).create(true).open(file) {
        let _ = writeln!(
            file,
            "{}-{:02}-{:02} {:02}:{:02}:{:02} {message}",
            t.wYear, t.wMonth, t.wDay, t.wHour, t.wMinute, t.wSecond
        );
    }
}

/// Moves a log that has grown too large to `<name>.log.1`.
pub fn rotate(file: &Path) {
    if fs::metadata(file).is_ok_and(|data| data.len() > LIMIT) {
        let _ = fs::rename(file, file.with_extension("log.1"));
    }
}
