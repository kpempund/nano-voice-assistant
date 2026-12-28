//! Starts Nano's helper programs, keeps them running and ends them with Nano.

use std::fs::{self, OpenOptions};
use std::net::{Ipv4Addr, SocketAddr, TcpStream};
use std::os::windows::io::AsRawHandle;
use std::os::windows::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::mpsc::{self, RecvTimeoutError, Sender};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

use win32job::{ExtendedLimitInfo, Job};

use crate::log;

const CREATE_NO_WINDOW: u32 = 0x0800_0000;
const TICK: Duration = Duration::from_millis(100);
const PROBE_STARTING: Duration = Duration::from_millis(250);
const PROBE_SETTLED: Duration = Duration::from_secs(3);
// Windows retries a refused connection for seconds; on this machine an open port answers at once.
const CONNECT_TIMEOUT: Duration = Duration::from_millis(200);
const NEEDS_LIMIT: Duration = Duration::from_secs(60);
const RESTART_DELAYS: [u64; 4] = [1, 2, 5, 10];
const RESTART_WINDOW: Duration = Duration::from_secs(600);

pub struct Service {
    pub name: &'static str,
    pub program: PathBuf,
    pub args: Vec<String>,
    pub cwd: PathBuf,
    /// Added to the variables the child gets from Nano.
    pub env: Vec<(String, String)>,
    /// The service is running when this port answers.
    pub port: u16,
    /// Ports that must answer before it is started.
    pub needs: Vec<u16>,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Status {
    Waiting,
    Running,
    /// Something Nano did not start has the port.
    External,
    Failed,
}

pub struct Supervisor {
    commands: Sender<Message>,
    thread: JoinHandle<()>,
}

enum Message {
    Want(String, bool),
    Stop,
}

impl Supervisor {
    pub fn start(
        services: Vec<Service>,
        logs: PathBuf,
        on_change: impl Fn(&str, &Status) + Send + 'static,
    ) -> Self {
        let (commands, inbox) = mpsc::channel();
        let thread = thread::spawn(move || {
            if let Err(error) = fs::create_dir_all(&logs) {
                log::error(format!("could not create {}: {error}", logs.display()));
            }
            let mut slots: Vec<Slot> = services.into_iter().map(Slot::new).collect();
            loop {
                match inbox.recv_timeout(TICK) {
                    Ok(Message::Want(name, on)) => {
                        for slot in slots.iter_mut().filter(|s| s.service.name == name) {
                            slot.want(on);
                        }
                    }
                    Err(RecvTimeoutError::Timeout) => {}
                    Ok(Message::Stop) | Err(RecvTimeoutError::Disconnected) => break,
                }
                for slot in &mut slots {
                    slot.tick(&logs);
                    if slot.status != slot.reported {
                        slot.reported = slot.status;
                        on_change(slot.service.name, &slot.status);
                    }
                }
            }
            for slot in &mut slots {
                slot.end();
            }
        });
        Self { commands, thread }
    }

    /// Starts or stops one service while Nano runs. All are wanted at the start.
    #[allow(dead_code)] // for the voice engine setting, which does not call it yet
    pub fn want(&self, name: &str, on: bool) {
        let _ = self.commands.send(Message::Want(name.to_string(), on));
    }

    pub fn stop(self) {
        let _ = self.commands.send(Message::Stop);
        if self.thread.join().is_err() {
            log::error("the service supervisor had stopped unexpectedly");
        }
    }
}

#[derive(Default)]
pub struct Restarts {
    first: Option<Instant>,
    count: usize,
}

impl Restarts {
    pub fn new() -> Self {
        Self::default()
    }

    /// How long to wait before starting again, or None to give up.
    pub fn next(&mut self, now: Instant) -> Option<Duration> {
        if self
            .first
            .is_none_or(|first| now.duration_since(first) > RESTART_WINDOW)
        {
            self.first = Some(now);
            self.count = 0;
        }
        let delay = RESTART_DELAYS.get(self.count)?;
        self.count += 1;
        Some(Duration::from_secs(*delay))
    }
}

struct Running {
    process: Child,
    // Closing it ends the child and everything the child started, also when Nano crashes.
    job: Job,
}

struct Slot {
    service: Service,
    wanted: bool,
    status: Status,
    reported: Status,
    child: Option<Running>,
    restarts: Restarts,
    gave_up: bool,
    retry_at: Instant,
    probe_at: Instant,
    needed_since: Option<Instant>,
}

impl Slot {
    fn new(service: Service) -> Self {
        let now = Instant::now();
        Self {
            service,
            wanted: true,
            status: Status::Waiting,
            reported: Status::Waiting,
            child: None,
            restarts: Restarts::new(),
            gave_up: false,
            retry_at: now,
            probe_at: now,
            needed_since: None,
        }
    }

    fn want(&mut self, on: bool) {
        if !on {
            self.end();
            if self.status != Status::External {
                self.status = Status::Waiting;
            }
        }
        self.wanted = on;
        self.forget_failures();
        self.probe_at = Instant::now();
    }

    fn forget_failures(&mut self) {
        self.restarts = Restarts::new();
        self.gave_up = false;
        self.retry_at = Instant::now();
        self.needed_since = None;
    }

    fn tick(&mut self, logs: &Path) {
        if !self.wanted {
            return;
        }
        let now = Instant::now();
        if let Some(running) = &mut self.child {
            match running.process.try_wait() {
                Ok(None) => {
                    if now >= self.probe_at {
                        let open = port_open(self.service.port);
                        self.status = if open {
                            Status::Running
                        } else {
                            Status::Waiting
                        };
                        self.probe_at = now + if open { PROBE_SETTLED } else { PROBE_STARTING };
                    }
                }
                Ok(Some(exit)) => self.exited(&exit.to_string(), now),
                Err(error) => self.exited(&error.to_string(), now),
            }
            return;
        }
        if now < self.probe_at {
            return;
        }
        if port_open(self.service.port) {
            self.forget_failures();
            self.status = Status::External;
            self.probe_at = now + PROBE_SETTLED;
            return;
        }
        self.probe_at = now + PROBE_STARTING;
        if self.status == Status::External {
            self.status = Status::Waiting;
        }
        if self.gave_up || now < self.retry_at {
            return;
        }
        if !self.service.needs.iter().all(|&port| port_open(port)) {
            let since = *self.needed_since.get_or_insert(now);
            if now.duration_since(since) >= NEEDS_LIMIT && self.status != Status::Failed {
                // It still starts if they open later.
                self.status = Status::Failed;
                log::error(format!(
                    "{}: nothing answers on the ports it needs, {:?}",
                    self.service.name, self.service.needs
                ));
            }
            return;
        }
        self.needed_since = None;
        match spawn(&self.service, logs) {
            Ok(running) => {
                self.child = Some(running);
                self.status = Status::Waiting;
            }
            Err(error) => {
                let message = format!(
                    "{}: cannot start {}: {error}",
                    self.service.name,
                    self.service.program.display()
                );
                log::error(&message);
                let file = logs.join(format!("{}.log", self.service.name));
                if let Err(error) = fs::write(file, message) {
                    log::error(format!("could not write the service log: {error}"));
                }
                self.gave_up = true;
                self.status = Status::Failed;
            }
        }
    }

    fn exited(&mut self, how: &str, now: Instant) {
        self.child = None;
        log::error(format!("{} stopped: {how}", self.service.name));
        self.probe_at = now + PROBE_STARTING;
        match self.restarts.next(now) {
            Some(delay) => {
                self.retry_at = now + delay;
                self.status = Status::Waiting;
            }
            None => {
                log::error(format!(
                    "{} stopped too often; not starting it again",
                    self.service.name
                ));
                self.gave_up = true;
                self.status = Status::Failed;
            }
        }
    }

    fn end(&mut self) {
        if let Some(Running { mut process, job }) = self.child.take() {
            drop(job);
            let _ = process.wait();
        }
    }
}

fn port_open(port: u16) -> bool {
    let address = SocketAddr::from((Ipv4Addr::LOCALHOST, port));
    TcpStream::connect_timeout(&address, CONNECT_TIMEOUT).is_ok()
}

fn spawn(service: &Service, logs: &Path) -> Result<Running, String> {
    // A program may start others that must outlive Nano (pc-control opens apps), if it asks to.
    let mut limits = ExtendedLimitInfo::new();
    limits.limit_kill_on_job_close().limit_breakaway_ok();
    let job = Job::create_with_limit_info(&limits).map_err(|error| error.to_string())?;

    let path = logs.join(format!("{}.log", service.name));
    log::rotate(&path);
    let output = || {
        OpenOptions::new()
            .append(true)
            .create(true)
            .open(&path)
            .map_or_else(|_| Stdio::null(), Stdio::from)
    };
    let mut process = Command::new(&service.program)
        .args(&service.args)
        .current_dir(&service.cwd)
        .envs(service.env.iter().map(|(key, value)| (key, value)))
        .stdin(Stdio::null())
        .stdout(output())
        .stderr(output())
        .creation_flags(CREATE_NO_WINDOW)
        .spawn()
        .map_err(|error| error.to_string())?;
    if let Err(error) = job.assign_process(process.as_raw_handle() as isize) {
        let _ = process.kill();
        let _ = process.wait();
        return Err(error.to_string());
    }
    Ok(Running { process, job })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs::OpenOptions;
    use std::net::TcpListener;
    use std::os::windows::fs::OpenOptionsExt;
    use std::sync::mpsc::{channel, Receiver};
    use std::thread::sleep;

    const HELPER_LOGS: &str = "NANO_TEST_HELPER_LOGS";

    fn logs(test: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("nano-{test}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    fn free_port() -> u16 {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        listener.local_addr().unwrap().port()
    }

    // cmd starts ping, so this also has a grandchild.
    fn pinger(port: u16, needs: Vec<u16>) -> Service {
        let args = ["/c", "ping", "-n", "60", "127.0.0.1"];
        Service {
            name: "ping",
            program: "cmd".into(),
            args: args.map(String::from).to_vec(),
            cwd: std::env::temp_dir(),
            env: Vec::new(),
            port,
            needs,
        }
    }

    fn start(service: Service, logs: &Path) -> (Supervisor, Receiver<Status>) {
        let (sender, statuses) = channel();
        let supervisor = Supervisor::start(vec![service], logs.to_path_buf(), move |_, status| {
            let _ = sender.send(*status);
        });
        (supervisor, statuses)
    }

    fn next(statuses: &Receiver<Status>) -> Status {
        statuses.recv_timeout(Duration::from_secs(10)).unwrap()
    }

    fn within(limit: Duration, done: impl Fn() -> bool) -> bool {
        let end = Instant::now() + limit;
        while !done() {
            if Instant::now() > end {
                return false;
            }
            sleep(Duration::from_millis(50));
        }
        true
    }

    // The child and its children inherit the log's handle, so it cannot be opened
    // unshared while any of them lives.
    fn in_use(log: &Path) -> bool {
        log.exists()
            && OpenOptions::new()
                .read(true)
                .share_mode(0)
                .open(log)
                .is_err()
    }

    fn pinging(log: &Path) -> bool {
        within(Duration::from_secs(10), || {
            fs::read_to_string(log).is_ok_and(|text| text.contains("127.0.0.1"))
        })
    }

    fn gone(log: &Path) -> bool {
        within(Duration::from_secs(2), || !in_use(log))
    }

    #[test]
    fn restarts_back_off_then_give_up() {
        let start = Instant::now();
        let mut restarts = Restarts::new();
        for seconds in [1, 2, 5, 10] {
            assert_eq!(restarts.next(start), Some(Duration::from_secs(seconds)));
        }
        assert_eq!(restarts.next(start + Duration::from_secs(599)), None);
    }

    #[test]
    fn restarts_begin_again_after_ten_minutes() {
        let start = Instant::now();
        let mut restarts = Restarts::new();
        restarts.next(start);
        restarts.next(start);
        let later = start + Duration::from_secs(601);
        assert_eq!(restarts.next(later), Some(Duration::from_secs(1)));
    }

    #[test]
    fn output_goes_to_the_log_and_stop_ends_the_whole_tree() {
        let dir = logs("stop");
        let log = dir.join("ping.log");
        let (supervisor, _statuses) = start(pinger(free_port(), Vec::new()), &dir);
        assert!(pinging(&log));
        assert!(in_use(&log));
        supervisor.stop();
        assert!(gone(&log));
    }

    #[test]
    fn a_taken_port_is_external_until_it_closes() {
        let dir = logs("external");
        let log = dir.join("ping.log");
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = listener.local_addr().unwrap().port();
        let (supervisor, statuses) = start(pinger(port, Vec::new()), &dir);
        assert_eq!(next(&statuses), Status::External);
        supervisor.want("ping", false);
        supervisor.want("ping", true);
        sleep(Duration::from_millis(500));
        assert!(!log.exists());
        drop(listener);
        assert_eq!(next(&statuses), Status::Waiting);
        assert!(pinging(&log));
        supervisor.stop();
    }

    #[test]
    fn waits_for_the_ports_it_needs() {
        let dir = logs("needs");
        let log = dir.join("ping.log");
        let needed = free_port();
        let (supervisor, _statuses) = start(pinger(free_port(), vec![needed]), &dir);
        sleep(Duration::from_millis(300));
        assert!(!log.exists());
        let _listener = TcpListener::bind(("127.0.0.1", needed)).unwrap();
        assert!(pinging(&log));
        supervisor.stop();
    }

    #[test]
    fn unwanted_stops_and_stays_stopped_until_wanted_again() {
        let dir = logs("want");
        let log = dir.join("ping.log");
        let (supervisor, _statuses) = start(pinger(free_port(), Vec::new()), &dir);
        assert!(pinging(&log));
        supervisor.want("ping", false);
        assert!(gone(&log));
        sleep(Duration::from_millis(1500));
        assert!(!in_use(&log));
        supervisor.want("ping", true);
        assert!(within(Duration::from_secs(5), || in_use(&log)));
        supervisor.stop();
    }

    #[test]
    fn a_missing_program_fails_and_says_why() {
        let dir = logs("missing");
        let mut service = pinger(free_port(), Vec::new());
        service.program = dir.join("nothing.exe");
        let (supervisor, statuses) = start(service, &dir);
        assert_eq!(next(&statuses), Status::Failed);
        supervisor.stop();
        let log = fs::read_to_string(dir.join("ping.log")).unwrap();
        assert!(log.contains("nothing.exe"));
    }

    // Not a test of its own: the next one runs it in a second process and kills that.
    #[test]
    fn helper_that_holds_a_child() {
        let Some(dir) = std::env::var_os(HELPER_LOGS) else {
            return;
        };
        let _supervisor = start(pinger(free_port(), Vec::new()), Path::new(&dir));
        sleep(Duration::from_secs(60));
    }

    #[test]
    fn no_child_survives_a_killed_parent() {
        let dir = logs("killed");
        let log = dir.join("ping.log");
        let mut parent = Command::new(std::env::current_exe().unwrap())
            .args(["supervisor::tests::helper_that_holds_a_child", "--exact"])
            .env(HELPER_LOGS, &dir)
            .stdout(Stdio::null())
            .spawn()
            .unwrap();
        let started = pinging(&log);
        parent.kill().unwrap();
        parent.wait().unwrap();
        assert!(started);
        assert!(gone(&log));
    }
}
