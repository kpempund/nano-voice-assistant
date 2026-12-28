//! Where Nano's code and the user's data are.

use std::collections::HashMap;
use std::ffi::OsString;
use std::fs;
use std::path::{Path, PathBuf};

pub struct Home {
    /// The checkout the services are run from.
    pub code: PathBuf,
    /// The folder that has `.env`, `secrets/` and `data/`.
    pub data: PathBuf,
}

impl Home {
    pub fn find() -> Result<Home, String> {
        // desktop/src-tauri is two folders below the checkout.
        let built_from = Path::new(env!("CARGO_MANIFEST_DIR"));
        resolve(
            std::env::var_os("NANO_HOME"),
            std::env::var_os("NANO_DATA_HOME"),
            option_env!("NANO_DATA_HOME"),
            built_from.ancestors().nth(2).unwrap_or(built_from),
        )
    }

    pub fn logs(&self) -> PathBuf {
        self.data.join("data").join("logs")
    }

    /// Everything set in `.env`. It is not loaded into Nano's own environment, which every
    /// service would inherit.
    pub fn env(&self) -> HashMap<String, String> {
        parse_env(&fs::read_to_string(self.data.join(".env")).unwrap_or_default())
    }
}

fn resolve(
    home: Option<OsString>,
    data: Option<OsString>,
    built_data: Option<&str>,
    checkout: &Path,
) -> Result<Home, String> {
    let set = |value: Option<OsString>| value.filter(|v| !v.is_empty()).map(PathBuf::from);
    let code = set(home).unwrap_or_else(|| checkout.to_path_buf());
    if !code.join("infra/docker-compose.yml").is_file() {
        return Err(format!(
            "Nano's files are not in {}.\n\nSet NANO_HOME to the folder of the Nano checkout.",
            code.display()
        ));
    }
    let data = set(data)
        .or_else(|| set(built_data.map(OsString::from)))
        .unwrap_or_else(|| code.clone());
    Ok(Home { code, data })
}

fn parse_env(text: &str) -> HashMap<String, String> {
    let mut found = HashMap::new();
    for line in text.trim_start_matches('\u{feff}').lines() {
        let line = line.trim();
        let line = line.strip_prefix("export ").unwrap_or(line);
        let Some((name, value)) = line.split_once('=') else {
            continue;
        };
        if name.starts_with('#') {
            continue;
        }
        let value = value.trim();
        let value = match value.chars().next() {
            Some(quote @ ('"' | '\'')) => value[1..].split(quote).next().unwrap_or(""),
            Some('#') => "",
            _ => value.split(" #").next().unwrap_or("").trim_end(),
        };
        found.insert(name.trim().to_string(), value.to_string());
    }
    found
}

#[cfg(test)]
mod tests {
    use super::*;

    fn checkout(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("nano-home-{name}-{}", std::process::id()));
        fs::create_dir_all(dir.join("infra")).unwrap();
        fs::write(dir.join("infra/docker-compose.yml"), "").unwrap();
        dir
    }

    #[test]
    fn the_environment_wins_over_the_build() {
        let code = checkout("env");
        let home = resolve(None, Some("D:/run".into()), Some("D:/built"), &code).unwrap();
        assert_eq!(home.code, code);
        assert_eq!(home.data, PathBuf::from("D:/run"));
        let home = resolve(None, None, Some("D:/built"), &code).unwrap();
        assert_eq!(home.data, PathBuf::from("D:/built"));
        let home = resolve(
            Some(code.clone().into()),
            Some("".into()),
            None,
            Path::new("x"),
        )
        .unwrap();
        assert_eq!(home.data, code);
    }

    #[test]
    fn a_folder_that_is_not_nano_is_refused() {
        let error = resolve(None, None, None, Path::new("D:/nowhere"))
            .err()
            .unwrap();
        assert!(error.contains("NANO_HOME"));
    }

    #[test]
    fn reads_env_text_like_python_does() {
        let value = |text| parse_env(text).remove("KEY").unwrap_or_default();
        assert_eq!(value("A=1\nKEY=abc\n"), "abc");
        assert_eq!(value("export KEY = \"a b\"\r\n"), "a b");
        assert_eq!(value("KEY='a # b'\n"), "a # b");
        assert_eq!(value("KEY=abc # mine\n"), "abc");
        assert_eq!(value("KEY=ab=c==\n"), "ab=c==");
        assert_eq!(value("KEY=\n"), "");
        assert_eq!(value("KEY=   # not set\n"), "");
        assert_eq!(value("#KEY=abc\n"), "");
        assert_eq!(value("KEY=old\nKEY=new\n"), "new");
        assert_eq!(value("\u{feff}KEY=abc\n"), "abc");
    }
}
