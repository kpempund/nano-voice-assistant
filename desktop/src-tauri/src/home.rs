//! Where Nano's code and the user's data are.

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

    /// One value from `.env`, or "". The file is not loaded into Nano's own environment,
    /// which every service would inherit.
    pub fn env_value(&self, key: &str) -> String {
        let text = fs::read_to_string(self.data.join(".env")).unwrap_or_default();
        env_value(&text, key)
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

fn env_value(text: &str, key: &str) -> String {
    let mut found = "";
    for line in text.lines() {
        let line = line.trim();
        let line = line.strip_prefix("export ").unwrap_or(line);
        let Some((name, value)) = line.split_once('=') else {
            continue;
        };
        if name.trim() != key {
            continue;
        }
        let value = value.trim();
        found = match value.chars().next() {
            Some(quote @ ('"' | '\'')) => value[1..].split(quote).next().unwrap_or(""),
            Some('#') => "",
            _ => value.split(" #").next().unwrap_or("").trim_end(),
        };
    }
    found.to_string()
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
    fn reads_one_value_from_env_text() {
        let value = |text| env_value(text, "NANO_PC_TOKEN");
        assert_eq!(value("A=1\nNANO_PC_TOKEN=abc\n"), "abc");
        assert_eq!(value("export NANO_PC_TOKEN = \"a b\"\r\n"), "a b");
        assert_eq!(value("NANO_PC_TOKEN=abc # mine\n"), "abc");
        assert_eq!(value("NANO_PC_TOKEN=\n"), "");
        assert_eq!(value("NANO_PC_TOKEN=   # not set\n"), "");
        assert_eq!(value("#NANO_PC_TOKEN=abc\n"), "");
    }
}
