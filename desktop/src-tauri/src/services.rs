//! The programs Nano starts.

use std::path::PathBuf;

use crate::home::Home;
use crate::log;
use crate::supervisor::Service;

pub fn services(home: &Home) -> Vec<Service> {
    let pc_control = home.code.join("services/pc-control");
    // host-stats needs no packages, so it borrows this interpreter.
    let python = pc_control.join(".venv/Scripts/pythonw.exe");
    if !python.is_file() {
        log::error(format!(
            "pc-control is not installed: run `uv sync --project services/pc-control` in {}",
            home.code.display()
        ));
    }
    // What a Python program prints goes to a file, where the defaults would delay it and
    // fail on Thai.
    let python_env = [("PYTHONUNBUFFERED", "1"), ("PYTHONUTF8", "1")]
        .map(|(key, value)| (key.to_string(), value.to_string()));

    let mut services = Vec::new();
    // Without a token Nano does not offer PC control, and the program would only exit.
    if !home.env_value("NANO_PC_TOKEN").is_empty() {
        let mut env = python_env.to_vec();
        env.push(("NANO_DATA_HOME".into(), path_text(home.data.clone())));
        services.push(Service {
            name: "pc-control",
            program: python.clone(),
            args: vec!["-m".into(), "pc_control".into()],
            cwd: pc_control,
            env,
            port: 8091,
            needs: Vec::new(),
        });
    } else {
        log::error("pc-control not started: no NANO_PC_TOKEN in .env");
    }
    services.push(Service {
        name: "host-stats",
        program: python,
        args: vec![path_text(
            home.code.join("services/host-stats/host_stats.py"),
        )],
        cwd: home.code.clone(),
        env: python_env.to_vec(),
        port: 8090,
        needs: Vec::new(),
    });
    services
}

fn path_text(path: PathBuf) -> String {
    path.to_string_lossy().into_owned()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    fn names(env: &str) -> Vec<&'static str> {
        let dir = std::env::temp_dir().join(format!("nano-services-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        fs::write(dir.join(".env"), env).unwrap();
        let home = Home {
            code: dir.clone(),
            data: dir,
        };
        services(&home).iter().map(|s| s.name).collect()
    }

    #[test]
    fn pc_control_needs_a_token() {
        assert_eq!(names("NANO_PC_TOKEN=\n"), ["host-stats"]);
        assert_eq!(names("NANO_PC_TOKEN=abc\n"), ["pc-control", "host-stats"]);
    }
}
