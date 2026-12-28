//! The programs Nano starts.

use std::path::{Path, PathBuf};

use crate::home::Home;
use crate::log;
use crate::supervisor::Service;

const LIVEKIT: u16 = 7880;
const ASR: u16 = 8000;
const GOOGLE: u16 = 8001;
const WAYU: u16 = 8002;
const API: u16 = 8080;
const AGENT: u16 = 8081;
const HOST_STATS: u16 = 8090;
const PC_CONTROL: u16 = 8091;

/// Runs only while it is the voice that Nano uses, or that Settings shows.
pub const LOCAL_VOICE: &str = "wayu-tts";

/// What Nano starts. With `in_docker`, only what never runs in a container.
pub fn services(home: &Home, in_docker: bool) -> Vec<Service> {
    let mut services = beside_docker(home);
    if !in_docker {
        services.extend(instead_of_docker(home));
    }
    for service in &services {
        // An optional service says so when it is started.
        if !service.on_demand && !service.program.is_file() {
            log::error(format!(
                "{} is not installed: run infra\\setup-native.ps1 in {}",
                service.name,
                home.code.display()
            ));
        }
    }
    services
}

fn beside_docker(home: &Home) -> Vec<Service> {
    let pc_control = home.code.join("services/pc-control");
    // host-stats needs no packages, so it borrows this interpreter.
    let python = pc_control.join(".venv/Scripts/pythonw.exe");

    let mut services = Vec::new();
    // Without a token Nano does not offer PC control, and the program would only exit.
    if home
        .env()
        .get("NANO_PC_TOKEN")
        .is_some_and(|t| !t.is_empty())
    {
        services.push(Service {
            name: "pc-control",
            program: python.clone(),
            args: words("-m pc_control"),
            cwd: pc_control,
            env: python_env([("NANO_DATA_HOME", text(&home.data))]),
            port: PC_CONTROL,
            needs: Vec::new(),
            on_demand: false,
        });
    } else {
        log::error("pc-control not started: no NANO_PC_TOKEN in .env");
    }
    services.push(Service {
        name: "host-stats",
        program: python,
        args: vec![text(&home.code.join("services/host-stats/host_stats.py"))],
        cwd: home.code.clone(),
        env: python_env([]),
        port: HOST_STATS,
        needs: Vec::new(),
        on_demand: false,
    });
    services
}

/// The services of infra/docker-compose.yml, at the same ports.
fn instead_of_docker(home: &Home) -> Vec<Service> {
    let data = home.data.join("data");
    let set = home.env();
    let value = |key: &str, default: &str| match set.get(key) {
        Some(value) if !value.is_empty() => value.clone(),
        _ => default.to_string(),
    };
    let sessions = text(&data.join("sessions"));
    let google = text(&data.join("google/credentials"));
    // Not "localhost": Windows tries ::1 first, where nothing listens, and that costs time.
    let livekit_url = format!("ws://127.0.0.1:{LIVEKIT}");
    let asr_url = format!("ws://127.0.0.1:{ASR}/v1/realtime");
    let google_url = format!("http://127.0.0.1:{GOOGLE}/mcp");

    let livekit = Service {
        name: "livekit",
        program: data.join("bin/livekit-server.exe"),
        args: vec![
            "--config".into(),
            text(&home.code.join("infra/livekit.yaml")),
        ],
        cwd: data.clone(),
        env: Vec::new(),
        port: LIVEKIT,
        needs: Vec::new(),
        on_demand: false,
    };
    let asr = Service {
        name: "asr",
        program: home
            .code
            .join("services/asr-rs/target/release/nano-asr.exe"),
        args: vec!["--models".into(), text(&data.join("models"))],
        cwd: data.clone(),
        env: Vec::new(),
        port: ASR,
        needs: Vec::new(),
        on_demand: false,
    };
    let workspace = home.code.join("services/workspace-mcp");
    let secret = value(
        "GOOGLE_CLIENT_SECRET_PATH",
        "secrets/google_client_secret.json",
    );
    let workspace_mcp = Service {
        name: "workspace-mcp",
        program: workspace.join(".venv/Scripts/workspace-mcp.exe"),
        args: words(
            "--single-user --transport streamable-http \
             --permissions gmail:readonly+drafts+send calendar:full contacts:readonly",
        ),
        cwd: workspace,
        env: python_env([
            ("WORKSPACE_MCP_HOST", "127.0.0.1".into()),
            ("WORKSPACE_MCP_PORT", GOOGLE.to_string()),
            // Otherwise it takes another port when this one is in use, and nothing finds it.
            ("WORKSPACE_MCP_PORT_FALLBACK_COUNT", "0".into()),
            ("WORKSPACE_MCP_CREDENTIALS_DIR", google.clone()),
            ("WORKSPACE_MCP_LOG_DIR", text(&home.logs())),
            ("GOOGLE_CLIENT_SECRET_PATH", text(&home.data.join(secret))),
            (
                "GOOGLE_OAUTH_REDIRECT_URI",
                format!("http://localhost:{GOOGLE}/oauth2callback"),
            ),
            ("OAUTHLIB_INSECURE_TRANSPORT", "1".into()),
            ("USER_GOOGLE_EMAIL", value("USER_GOOGLE_EMAIL", "")),
        ]),
        port: GOOGLE,
        needs: Vec::new(),
        on_demand: false,
    };
    let api_code = home.code.join("api");
    let api = Service {
        name: "api",
        // Not pythonw: nvidia-smi would open a console window of its own.
        program: api_code.join(".venv/Scripts/python.exe"),
        args: words(&format!(
            "-m uvicorn nano_api.app:app --host 127.0.0.1 --port {API}"
        )),
        cwd: api_code,
        env: python_env([
            ("LIVEKIT_API_KEY", "devkey".into()), // as in infra/livekit.yaml
            ("LIVEKIT_API_SECRET", "secret".into()),
            ("ASR_WS_URL", asr_url.clone()),
            ("WORKSPACE_MCP_URL", google_url.clone()),
            ("PAXA_API_KEY", value("PAXA_API_KEY", "")), // voice samples in Settings
            ("SESSIONS_DIR", sessions.clone()),
            ("NANO_DB_PATH", text(&data.join("nano.db"))),
            ("GOOGLE_CREDS_DIR", google),
            ("HOST_STATS_URL", format!("http://127.0.0.1:{HOST_STATS}/")),
            ("WEB_ORIGIN", value("WEB_ORIGIN", "http://localhost:5173")),
        ]),
        port: API,
        needs: Vec::new(),
        on_demand: false,
    };
    let agent_code = home.code.join("agent");
    let mut agent_env: Vec<(String, String)> = set.into_iter().collect();
    // Later ones win, so the addresses in .env do not count.
    agent_env.extend(python_env([
        ("LIVEKIT_URL", livekit_url),
        ("LIVEKIT_API_KEY", "devkey".into()), // as in infra/livekit.yaml
        ("LIVEKIT_API_SECRET", "secret".into()),
        ("ASR_WS_URL", asr_url),
        ("WAYU_URL", format!("http://127.0.0.1:{WAYU}")),
        ("WORKSPACE_MCP_URL", google_url),
        ("API_URL", format!("http://127.0.0.1:{API}")),
        ("NANO_PC_URL", format!("http://127.0.0.1:{PC_CONTROL}/mcp")),
        ("SESSIONS_DIR", sessions),
    ]));
    let agent = Service {
        name: "agent",
        // Not pythonw: Claude Code would open a console window of its own.
        program: agent_code.join(".venv/Scripts/python.exe"),
        args: words("-m nano.main start"),
        cwd: agent_code,
        env: agent_env,
        port: AGENT,
        needs: vec![LIVEKIT, API],
        on_demand: false,
    };
    let wayu_code = home.code.join("services/wayu-tts");
    let wayu = Service {
        name: LOCAL_VOICE,
        program: wayu_code.join(".venv/Scripts/python.exe"),
        args: words("serve.py"),
        cwd: wayu_code,
        env: python_env([
            ("WAYU_VOICE", "f_young_warm".into()),
            ("WAYU_SPEED", "1.0".into()),
            ("WAYU_PAUSE", "0".into()),
            ("WAYU_SEED", "0".into()),
            ("HF_HOME", text(&data.join("models/.hf"))),
        ]),
        port: WAYU,
        needs: Vec::new(),
        // It takes 2 GB of RAM and 0.7 GB on the GPU.
        on_demand: true,
    };
    vec![livekit, asr, workspace_mcp, api, agent, wayu]
}

fn python_env<const N: usize>(more: [(&str, String); N]) -> Vec<(String, String)> {
    // What a Python program prints goes to a file, where the defaults would delay it and
    // fail on Thai.
    let always = [("PYTHONUNBUFFERED", "1".into()), ("PYTHONUTF8", "1".into())];
    always
        .into_iter()
        .chain(more)
        .map(|(key, value)| (key.to_string(), value))
        .collect()
}

fn words(args: &str) -> Vec<String> {
    args.split_whitespace().map(String::from).collect()
}

fn text(path: &Path) -> String {
    // One kind of slash: a mixed path works, but reads badly in a log.
    PathBuf::from(path.to_string_lossy().replace('/', "\\"))
        .to_string_lossy()
        .into_owned()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashMap;
    use std::fs;

    const ENV: &str = "OPENAI_API_KEY=sk-o\nCLAUDE_CODE_OAUTH_TOKEN=sk-c\nPAXA_API_KEY=pxa\n\
        NANO_PC_TOKEN=pc\nLIVEKIT_URL=ws://localhost:7880\nASR_WS_URL=ws://asr:8000/v1/realtime\n\
        USER_DISPLAY_NAME=KP\n";

    fn all(name: &str, env: &str, in_docker: bool) -> Vec<Service> {
        let dir = std::env::temp_dir().join(format!("nano-services-{name}-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        fs::write(dir.join(".env"), env).unwrap();
        let home = Home {
            code: PathBuf::from("C:/code"),
            data: dir,
        };
        services(&home, in_docker)
    }

    fn names(services: &[Service]) -> Vec<&str> {
        services.iter().map(|s| s.name).collect()
    }

    /// What the child sees: the last value of a name wins.
    fn env_of(service: &Service) -> HashMap<&str, &str> {
        let pairs = service.env.iter();
        pairs.map(|(k, v)| (k.as_str(), v.as_str())).collect()
    }

    #[test]
    fn pc_control_needs_a_token() {
        let without = all("without", "NANO_PC_TOKEN=\n", true);
        assert_eq!(names(&without), ["host-stats"]);
        let with = all("with", "NANO_PC_TOKEN=abc\n", true);
        assert_eq!(names(&with), ["pc-control", "host-stats"]);
    }

    #[test]
    fn starts_everything_docker_did() {
        let services = all("all", ENV, false);
        let ports: Vec<_> = services
            .iter()
            .map(|s| (s.name, s.port, s.needs.as_slice()))
            .collect();
        let none: &[u16] = &[];
        assert_eq!(
            ports,
            [
                ("pc-control", 8091, none),
                ("host-stats", 8090, none),
                ("livekit", 7880, none),
                ("asr", 8000, none),
                ("workspace-mcp", 8001, none),
                ("api", 8080, none),
                ("agent", 8081, &[7880, 8080]),
                ("wayu-tts", 8002, none),
            ]
        );
        let on_demand: Vec<_> = services.iter().filter(|s| s.on_demand).collect();
        assert_eq!(on_demand.len(), 1);
        assert_eq!(on_demand[0].name, LOCAL_VOICE);
        let env = env_of(on_demand[0]);
        assert_eq!(
            (env["WAYU_VOICE"], env["WAYU_SPEED"]),
            ("f_young_warm", "1.0")
        );
        assert_eq!((env["WAYU_PAUSE"], env["WAYU_SEED"]), ("0", "0"));
    }

    #[test]
    fn keys_reach_only_the_services_that_use_them() {
        for service in all("keys", ENV, false) {
            let env = env_of(&service);
            for (key, users) in [
                ("OPENAI_API_KEY", &["agent"][..]),
                ("CLAUDE_CODE_OAUTH_TOKEN", &["agent"]),
                ("PAXA_API_KEY", &["agent", "api"]),
            ] {
                assert_eq!(
                    env.contains_key(key),
                    users.contains(&service.name),
                    "{key} in {}",
                    service.name
                );
            }
        }
    }

    #[test]
    fn the_agent_gets_env_but_not_its_addresses() {
        let services = all("agent", ENV, false);
        let agent = services.iter().find(|s| s.name == "agent").unwrap();
        let env = env_of(agent);
        assert_eq!(env["USER_DISPLAY_NAME"], "KP");
        assert_eq!(env["LIVEKIT_URL"], "ws://127.0.0.1:7880");
        assert_eq!(env["ASR_WS_URL"], "ws://127.0.0.1:8000/v1/realtime");
    }

    #[test]
    fn nothing_takes_requests_from_the_network() {
        let services = all("bind", ENV, false);
        let of = |name| services.iter().find(|s| s.name == name).unwrap();
        let livekit = include_str!("../../../infra/livekit.yaml");
        assert!(livekit.contains("bind_addresses: [\"127.0.0.1\"]"));
        assert!(of("api").args.join(" ").contains("--host 127.0.0.1"));
        assert_eq!(
            env_of(of("workspace-mcp"))["WORKSPACE_MCP_HOST"],
            "127.0.0.1"
        );
    }
}
