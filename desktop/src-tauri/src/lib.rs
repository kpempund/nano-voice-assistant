mod docker;
mod esc_hook;
mod home;
mod hotkey;
mod log;
mod network;
mod popup;
mod services;
mod supervisor;
mod tray;

use std::net::{Ipv4Addr, SocketAddr, TcpStream};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use std::thread;
use std::time::Duration;

use home::Home;
use supervisor::{Status, Supervisor};
use tauri::webview::{NewWindowResponse, PermissionKind, PermissionResponse};
use tauri::{
    App, AppHandle, Manager, RunEvent, Url, WebviewUrl, WebviewWindowBuilder, WindowEvent,
};
use tauri_plugin_autostart::MacosLauncher;
use tauri_plugin_opener::OpenerExt;
use windows::core::{w, HSTRING};
use windows::Win32::UI::WindowsAndMessaging::{
    MessageBoxW, IDYES, MB_ICONERROR, MB_ICONQUESTION, MB_OK, MB_YESNO,
};

// Passing any argument replaces wry's own list, so its --disable-features is repeated here.
// Every window needs this exact string: WebView2 rejects two windows that differ.
const BROWSER_ARGS: &str = "--disable-features=msWebOOUI,msPdfOOUI,msSmartScreenProtection \
    --autoplay-policy=no-user-gesture-required --disable-background-timer-throttling \
    --disable-renderer-backgrounding --disable-backgrounding-occluded-windows";

const APP_ORIGIN: &str = "http://tauri.localhost";
const DEV_ORIGIN: &str = "http://localhost:5173";
const HIDDEN_FLAG: &str = "--hidden";

/// Kept so that Quit can stop the services and the page can turn the local voice on or off.
#[derive(Default)]
struct Services {
    supervisor: Mutex<Option<Supervisor>>,
    /// Also what the page asked for before the services were started.
    local_voice: AtomicBool,
}

impl Services {
    fn set(&self, supervisor: Supervisor) {
        if let Ok(mut current) = self.supervisor.lock() {
            supervisor.want(
                services::LOCAL_VOICE,
                self.local_voice.load(Ordering::SeqCst),
            );
            *current = Some(supervisor);
        }
    }
}

#[tauri::command]
fn use_local_voice(on: bool, services: tauri::State<Services>) {
    if let Ok(supervisor) = services.supervisor.lock() {
        services.local_voice.store(on, Ordering::SeqCst);
        if let Some(supervisor) = supervisor.as_ref() {
            supervisor.want(services::LOCAL_VOICE, on);
        }
    }
}

pub fn run() {
    let home = match Home::find() {
        Ok(home) => home,
        Err(message) => return show_error(&message),
    };
    log::init(&home.logs());

    tauri::Builder::default()
        // Must come first, so a second launch stops before anything else starts.
        .plugin(tauri_plugin_single_instance::init(|app, args, _| {
            if !start_hidden(&args) {
                show_main(app);
            }
        }))
        .plugin(tauri_plugin_autostart::init(
            MacosLauncher::LaunchAgent,
            Some(vec![HIDDEN_FLAG]),
        ))
        .plugin(
            // Its click script needs a permission we do not give; on_new_window handles links.
            tauri_plugin_opener::Builder::new()
                .open_js_links_on_click(false)
                .build(),
        )
        .plugin(tauri_plugin_global_shortcut::Builder::new().build())
        .manage(hotkey::Hotkey::default())
        .manage(popup::Shown::default())
        .manage(Services::default())
        .invoke_handler(tauri::generate_handler![
            hotkey::set_hotkey,
            popup::popup_layout,
            popup::popup_hide,
            use_local_voice
        ])
        .setup(move |app| {
            let args: Vec<String> = std::env::args().collect();
            open_main_window(app, !start_hidden(&args))?;
            popup::build(app)?;
            tray::build(app.handle())?;
            let handle = app.handle().clone();
            // After the tray, which shows what goes wrong. Aside, because it may wait for Docker and
            // for an answer.
            thread::spawn(move || {
                let in_docker = !replace_containers();
                let supervisor = start_services(&handle, &home, in_docker);
                handle.state::<Services>().set(supervisor);
                if !in_docker {
                    follow_network(&handle);
                }
            });
            Ok(())
        })
        // Neither window is destroyed by closing it: the main one holds the voice session and only
        // hides, and the popup hides itself.
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                if window.label() != "main" {
                    return;
                }
                if let Err(error) = window.hide() {
                    log::error(format!("could not hide the window: {error}"));
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("error while running Nano")
        .run(|app, event| {
            if let RunEvent::Exit = event {
                let services = app.try_state::<Services>();
                if let Some(supervisor) = services.and_then(|s| s.supervisor.lock().ok()?.take()) {
                    supervisor.stop();
                }
            }
        });
}

/// False if Nano's containers run and are to go on running. Half of them and half of Nano's own
/// services would not work together: they do not reach each other.
fn replace_containers() -> bool {
    // Docker is slow to answer, so it is asked only if something has one of the ports.
    if ![7880, 8080].into_iter().any(port_open) {
        return true;
    }
    let containers = docker::containers_running();
    if containers.is_empty() {
        return true;
    }
    let answer = unsafe {
        MessageBoxW(
            None,
            w!("Nano's Docker services are running. Stop them and use the built-in ones?\n\nThe containers and their data are kept."),
            w!("Nano"),
            MB_YESNO | MB_ICONQUESTION,
        )
    };
    if answer != IDYES {
        return false;
    }
    docker::stop(&containers);
    true
}

/// Runs until Nano quits.
fn follow_network(app: &AppHandle) {
    let mut watch = network::Watch::new(network::addresses());
    loop {
        thread::sleep(Duration::from_secs(3));
        if !watch.check(network::addresses()) {
            continue;
        }
        let services = app.state::<Services>();
        let Ok(services) = services.supervisor.lock() else {
            return;
        };
        let Some(supervisor) = services.as_ref() else {
            return;
        };
        log::error("the network changed, so LiveKit starts again");
        supervisor.restart("livekit");
    }
}

fn port_open(port: u16) -> bool {
    let address = SocketAddr::from((Ipv4Addr::LOCALHOST, port));
    TcpStream::connect_timeout(&address, Duration::from_millis(200)).is_ok()
}

fn start_services(app: &AppHandle, home: &Home, in_docker: bool) -> Supervisor {
    let services = services::services(home, in_docker);
    let states: Vec<State> = services
        .iter()
        .map(|s| (s.name, s.port, Status::Waiting))
        .collect();
    let states = Mutex::new(states);
    let app = app.clone();
    Supervisor::start(services, home.logs(), move |name, status| {
        let Ok(mut states) = states.lock() else {
            return;
        };
        for state in states.iter_mut().filter(|(n, ..)| *n == name) {
            state.2 = *status;
        }
        let text = tooltip(&states, in_docker);
        // Not waited for: the main thread waits for this one when Nano quits.
        let handle = app.clone();
        if let Err(error) = app.run_on_main_thread(move || tray::set_status(&handle, &text)) {
            log::error(format!("could not set the tray tooltip: {error}"));
        }
    })
}

type State = (&'static str, u16, Status);

fn tooltip(states: &[State], in_docker: bool) -> String {
    if let Some((name, ..)) = states.iter().find(|s| s.2 == Status::Failed) {
        return format!("Nano: {name} is not running");
    }
    // These two may well be running already, for Nano in the browser.
    let foreign =
        |s: &&State| s.2 == Status::External && !["pc-control", "host-stats"].contains(&s.0);
    match states.iter().find(foreign) {
        Some((name, port, _)) if !in_docker => {
            format!("Nano: another program uses port {port}, which {name} needs")
        }
        _ => "Nano".to_string(),
    }
}

fn show_error(message: &str) {
    unsafe {
        MessageBoxW(
            None,
            &HSTRING::from(message),
            w!("Nano"),
            MB_OK | MB_ICONERROR,
        );
    }
}

fn start_hidden(args: &[String]) -> bool {
    args.iter().any(|arg| arg == HIDDEN_FLAG)
}

fn show_main(app: &AppHandle) {
    let Some(window) = app.get_webview_window("main") else {
        return;
    };
    let shown = window
        .unminimize()
        .and_then(|()| window.show())
        .and_then(|()| window.set_focus());
    if let Err(error) = shown {
        log::error(format!("could not show the window: {error}"));
    }
}

fn open_main_window(app: &App, visible: bool) -> tauri::Result<()> {
    let handle = app.handle().clone();
    WebviewWindowBuilder::new(app, "main", WebviewUrl::default())
        .title("Nano")
        .visible(visible)
        // Started hidden, the page must not believe it has the focus: the popup would stay away.
        .focused(visible)
        .inner_size(1280.0, 800.0)
        .min_inner_size(420.0, 600.0)
        .additional_browser_args(BROWSER_ARGS)
        // The request carries no origin; on_navigation is what keeps other pages out.
        .on_permission_request(|_, kind| match kind {
            PermissionKind::Microphone => PermissionResponse::Allow,
            _ => PermissionResponse::Default,
        })
        .on_navigation(|url| is_app_url(url, cfg!(debug_assertions)))
        .on_new_window(move |url, _| {
            if is_web_link(&url) {
                if let Err(error) = handle.opener().open_url(url.as_str(), None::<&str>) {
                    log::error(format!("could not open the browser: {error}"));
                }
            }
            NewWindowResponse::Deny
        })
        .build()?;
    Ok(())
}

fn is_app_url(url: &Url, debug: bool) -> bool {
    let origin = url.origin().ascii_serialization();
    origin == APP_ORIGIN || (debug && origin == DEV_ORIGIN)
}

fn is_web_link(url: &Url) -> bool {
    matches!(url.scheme(), "http" | "https")
}

#[cfg(test)]
mod tests {
    use super::*;

    fn url(s: &str) -> Url {
        Url::parse(s).unwrap()
    }

    #[test]
    fn starts_hidden_only_with_the_flag() {
        assert!(start_hidden(&["nano.exe".into(), "--hidden".into()]));
        assert!(!start_hidden(&["nano.exe".into()]));
    }

    #[test]
    fn the_window_stays_on_the_app() {
        assert!(is_app_url(&url("http://tauri.localhost/settings"), false));
        assert!(!is_app_url(
            &url("https://accounts.google.com/o/oauth2/auth"),
            false
        ));
        assert!(!is_app_url(
            &url("http://tauri.localhost.evil.example/"),
            false
        ));
        assert!(!is_app_url(&url("http://localhost:8080/"), true));
    }

    #[test]
    fn the_dev_server_counts_only_in_debug() {
        assert!(is_app_url(&url("http://localhost:5173/"), true));
        assert!(!is_app_url(&url("http://localhost:5173/"), false));
    }

    #[test]
    fn the_tooltip_names_the_first_service_that_failed() {
        let states = |b, c| [("a", 1, Status::Running), ("b", 2, b), ("c", 3, c)];
        let text = |b, c| tooltip(&states(b, c), false);
        assert_eq!(text(Status::Waiting, Status::Running), "Nano");
        assert_eq!(
            text(Status::Failed, Status::Failed),
            "Nano: b is not running"
        );
        assert_eq!(
            text(Status::External, Status::Failed),
            "Nano: c is not running"
        );
    }

    #[test]
    fn the_tooltip_tells_of_a_port_taken_by_another_program() {
        let taken = |name| [(name, 8081, Status::External)];
        assert_eq!(
            tooltip(&taken("agent"), false),
            "Nano: another program uses port 8081, which agent needs"
        );
        assert_eq!(tooltip(&taken("agent"), true), "Nano"); // it is Nano's container
        assert_eq!(tooltip(&taken("pc-control"), false), "Nano");
    }

    #[test]
    fn only_web_links_go_to_the_browser() {
        assert!(is_web_link(&url("https://accounts.google.com/")));
        assert!(is_web_link(&url("http://localhost:8000/authorize")));
        assert!(!is_web_link(&url("file:///C:/Windows/System32/calc.exe")));
        assert!(!is_web_link(&url("ms-settings:privacy")));
    }
}
