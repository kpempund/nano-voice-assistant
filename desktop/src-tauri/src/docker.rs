//! Nano's services as Docker containers, from before Nano started them itself.

use std::os::windows::process::CommandExt;
use std::process::Command;

use crate::log;

const CREATE_NO_WINDOW: u32 = 0x0800_0000;
/// The ones that have the ports of Nano's own services.
const CONTAINERS: [&str; 6] = [
    "infra-livekit-1",
    "infra-agent-1",
    "infra-api-1",
    "infra-asr-1",
    "infra-workspace-mcp-1",
    "infra-wayu-tts-1",
];

/// Nano's containers that run now; none if Docker does not.
pub fn containers_running() -> Vec<String> {
    match docker(&["ps", "--format", "{{.Names}}"]) {
        Ok(names) => ours(&names),
        Err(_) => Vec::new(),
    }
}

/// Stops the containers and keeps them and their volumes. A stopped container stays stopped
/// when Docker starts again.
pub fn stop(containers: &[String]) {
    let mut args = vec!["stop"];
    args.extend(containers.iter().map(String::as_str));
    if let Err(error) = docker(&args) {
        log::error(format!("could not stop the containers: {error}"));
    }
}

fn ours(names: &str) -> Vec<String> {
    names
        .lines()
        .map(str::trim)
        .filter(|name| CONTAINERS.contains(name))
        .map(String::from)
        .collect()
}

fn docker(args: &[&str]) -> Result<String, String> {
    let output = Command::new("docker")
        .args(args)
        .creation_flags(CREATE_NO_WINDOW)
        .output()
        .map_err(|error| error.to_string())?;
    if !output.status.success() {
        return Err(String::from_utf8_lossy(&output.stderr).trim().to_string());
    }
    Ok(String::from_utf8_lossy(&output.stdout).into_owned())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_containers_that_nano_replaces_count() {
        assert_eq!(
            ours("infra-web-1\r\ninfra-agent-1\nother-api-1\n"),
            ["infra-agent-1"]
        );
        assert!(ours("").is_empty());
    }
}
