use std::{
    io::{BufRead, BufReader, Read, Write},
    path::{Path, PathBuf},
    process::{Command, Stdio},
    sync::mpsc,
    time::{Duration, Instant},
};

use anyhow::{anyhow, Context, Result};
use uuid::Uuid;

use crate::{
    schema::{PlanReport, PlanRequest},
    sidecar_protocol::{parse_event, SidecarEvent},
};

pub const PYTHON_EXECUTABLE: &str = r"D:\anaconda\envs\langchain1.2\python.exe";
const PYTHON_GENERATION_BUDGET: Duration = Duration::from_secs(720);
const SIDECAR_EXIT_GRACE: Duration = Duration::from_secs(120);
const GENERATION_TIMEOUT: Duration = Duration::from_secs(
    PYTHON_GENERATION_BUDGET.as_secs() + SIDECAR_EXIT_GRACE.as_secs(),
);

pub fn generate_with_python(request: PlanRequest) -> Result<PlanReport> {
    generate_with_python_for_app(request, None, None, |_| {})
}

fn resolve_dotenv_path(resource_root: &Path, executable_path: &Path) -> Option<PathBuf> {
    let executable_dotenv = executable_path.parent().map(|parent| parent.join(".env"));
    let resource_dotenv = resource_root.join(".env");
    let project_root_dotenv = Path::new(env!("CARGO_MANIFEST_DIR"))
        .ancestors()
        .nth(3)
        .map(|project_root| project_root.join(".env"));
    [executable_dotenv, Some(resource_dotenv), project_root_dotenv]
        .into_iter()
        .flatten()
        .find(|candidate| candidate.is_file())
        .and_then(|candidate| candidate.canonicalize().ok())
}

fn configure_sidecar_environment(
    command: &mut Command,
    resource_root: &Path,
    executable_path: Option<&Path>,
    config_path: Option<&Path>,
) {
    command.env("TRAVEL_PLANNER_RESOURCE_DIR", resource_root);
    command.env_remove("TRAVEL_PLANNER_DOTENV_PATH");
    if let Some(executable_path) = executable_path {
        if let Some(dotenv_path) = resolve_dotenv_path(resource_root, executable_path) {
            command.env("TRAVEL_PLANNER_DOTENV_PATH", dotenv_path);
        }
    }
    if let Some(config_path) = config_path {
        command.env("TRAVEL_PLANNER_CONFIG_PATH", config_path);
    }
}

pub fn generate_with_python_for_app<F>(
    request: PlanRequest,
    resource_dir: Option<&Path>,
    config_path: Option<&Path>,
    on_progress: F,
) -> Result<PlanReport>
where
    F: FnMut(SidecarEvent),
{
    let sidecar_dir = resolve_sidecar_directory(resource_dir)?;
    let mut command = Command::new(PYTHON_EXECUTABLE);
    let resource_root = sidecar_dir.parent().unwrap_or(&sidecar_dir);
    command
        .args(["-m", "travel_planner_agent"])
        .current_dir(&sidecar_dir);
    let executable_path = std::env::current_exe().ok();
    configure_sidecar_environment(
        &mut command,
        resource_root,
        executable_path.as_deref(),
        config_path,
    );
    run_sidecar_command(command, request, GENERATION_TIMEOUT, on_progress)
}

pub fn resolve_sidecar_directory(start: Option<&Path>) -> Result<PathBuf> {
    let roots = start
        .map(Path::to_path_buf)
        .into_iter()
        .chain(std::iter::once(PathBuf::from(env!("CARGO_MANIFEST_DIR"))));

    for mut current in roots {
        if current.is_file() {
            current.pop();
        }
        loop {
            let candidate = current.join("sidecar");
            if candidate.join("travel_planner_agent").is_dir() {
                return candidate
                    .canonicalize()
                    .context("failed to canonicalize sidecar directory");
            }
            if !current.pop() {
                break;
            }
        }
    }

    Err(anyhow!("failed to locate Python sidecar directory"))
}

pub fn run_sidecar_command<F>(
    mut command: Command,
    request: PlanRequest,
    timeout: Duration,
    mut on_progress: F,
) -> Result<PlanReport>
where
    F: FnMut(SidecarEvent),
{
    let mut child = command
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .context("failed to start Python travel planner sidecar")?;

    let request_id = Uuid::new_v4().to_string();
    let request_line = serde_json::json!({
        "id": request_id,
        "type": "generate_plan",
        "payload": request,
    });
    let mut stdin = child
        .stdin
        .take()
        .context("sidecar stdin was unavailable")?;
    writeln!(stdin, "{}", serde_json::to_string(&request_line)?)?;
    drop(stdin);

    let stdout = child
        .stdout
        .take()
        .context("sidecar stdout was unavailable")?;
    let stderr = child
        .stderr
        .take()
        .context("sidecar stderr was unavailable")?;

    let (event_tx, event_rx) = mpsc::channel::<Result<SidecarEvent>>();
    std::thread::spawn(move || {
        for line in BufReader::new(stdout).lines() {
            let event = match line {
                Ok(line) => parse_event(&line).context("sidecar emitted invalid JSON event"),
                Err(error) => Err(error).context("failed to read sidecar output"),
            };
            if event_tx.send(event).is_err() {
                break;
            }
        }
    });

    let stderr_reader = std::thread::spawn(move || {
        let mut output = String::new();
        BufReader::new(stderr)
            .read_to_string(&mut output)
            .map(|_| output)
    });

    let deadline = Instant::now() + timeout;
    let terminal_result = loop {
        let remaining = deadline.saturating_duration_since(Instant::now());
        if remaining.is_zero() {
            let _ = child.kill();
            let _ = child.wait();
            return Err(anyhow!("sidecar generation timed out"));
        }
        let event = match event_rx.recv_timeout(remaining) {
            Ok(Ok(event)) => event,
            Ok(Err(error)) => {
                let _ = child.kill();
                let _ = child.wait();
                return Err(error);
            }
            Err(mpsc::RecvTimeoutError::Timeout) => {
                let _ = child.kill();
                let _ = child.wait();
                return Err(anyhow!("sidecar generation timed out"));
            }
            Err(mpsc::RecvTimeoutError::Disconnected) => {
                break Err(anyhow!("sidecar closed stdout without a result"));
            }
        };

        match event.kind.as_str() {
            "progress" => on_progress(event),
            "result" => break report_from_event(event),
            "error" => break Err(sidecar_error(event)),
            _ => {}
        }
    };

    let status = loop {
        if let Some(status) = child.try_wait().context("failed to poll Python sidecar")? {
            break status;
        }
        if Instant::now() >= deadline {
            let _ = child.kill();
            let status = child
                .wait()
                .context("failed to reap timed-out Python sidecar")?;
            let _ = stderr_reader.join();
            return Err(anyhow!(
                "sidecar generation timed out while waiting for exit ({status})"
            ));
        }
        std::thread::sleep(Duration::from_millis(10));
    };
    let stderr = stderr_reader
        .join()
        .map_err(|_| anyhow!("failed to collect sidecar stderr"))??;
    terminal_result
        .with_context(|| format!("sidecar exited with status {status}; stderr: {stderr}"))
}

#[cfg(test)]
fn parse_result_event(line: &str) -> Result<PlanReport> {
    let event = parse_event(line).context("sidecar emitted invalid JSON event")?;
    if event.kind != "result" {
        return Err(anyhow!("expected result event, received {}", event.kind));
    }
    report_from_event(event)
}

fn report_from_event(event: SidecarEvent) -> Result<PlanReport> {
    let payload = event
        .payload
        .ok_or_else(|| anyhow!("sidecar result event missing payload"))?;
    serde_json::from_value(payload).context("sidecar result payload was not a plan report")
}

fn sidecar_error(event: SidecarEvent) -> anyhow::Error {
    let code = event
        .code
        .map(|code| format!(" ({code})"))
        .unwrap_or_default();
    let message = event
        .message
        .unwrap_or_else(|| "sidecar returned an error without a message".to_owned());
    anyhow!("sidecar returned error{code}: {message}")
}

#[cfg(test)]
mod tests {
    use std::{path::Path, process::Command, time::Duration};

    use super::{
        configure_sidecar_environment, parse_result_event, resolve_dotenv_path,
        resolve_sidecar_directory, run_sidecar_command, GENERATION_TIMEOUT,
        PYTHON_EXECUTABLE, PYTHON_GENERATION_BUDGET,
    };
    use crate::schema::PlanRequest;

    #[test]
    fn parses_result_event_into_a_plan_report() {
        let event = r#"{"id":"req_001","type":"result","payload":{"overview":{"destination":"杭州","date_range":"2026-08-10 至 2026-08-12","trip_days":3,"budget_range":"1500-3000 元","preference_fit":"适合轻松旅行"},"transport":[],"weather":{"mode":"seasonal_guidance","summary":"使用季节性建议","packing_notes":[]},"accommodations":[],"attractions":[],"daily_itinerary":[],"budget_estimate":[],"practical_reminders":[]}}"#;

        let report = parse_result_event(event).unwrap();

        assert_eq!(report.overview.destination, "杭州");
    }

    #[test]
    fn rejects_result_events_without_a_payload() {
        let error = parse_result_event(r#"{"id":"req_001","type":"result"}"#).unwrap_err();

        assert!(error.to_string().contains("missing payload"));
    }

    #[test]
    fn resolves_the_sidecar_when_launching_from_the_desktop_directory() {
        let desktop_directory = Path::new(env!("CARGO_MANIFEST_DIR"))
            .parent()
            .expect("src-tauri must be under the desktop app");
        assert!(!desktop_directory.join("sidecar").exists());

        let sidecar_directory = resolve_sidecar_directory(Some(desktop_directory)).unwrap();

        assert!(sidecar_directory.is_absolute());
        assert!(sidecar_directory.join("travel_planner_agent").is_dir());
    }

    #[test]
    fn prefers_dotenv_beside_the_executable_over_resource_root() {
        let directory = tempfile::tempdir().unwrap();
        let executable = directory
            .path()
            .join("desktop")
            .join("travel-planner-agent.exe");
        let resource_root = directory.path().join("resources");
        std::fs::create_dir_all(executable.parent().unwrap()).unwrap();
        std::fs::create_dir_all(&resource_root).unwrap();
        std::fs::write(
            executable.parent().unwrap().join(".env"),
            "EMBED_DIMENSION=4096\n",
        )
        .unwrap();
        std::fs::write(resource_root.join(".env"), "EMBED_DIMENSION=1536\n").unwrap();

        assert_eq!(
            resolve_dotenv_path(&resource_root, &executable),
            Some(
                executable
                    .parent()
                    .unwrap()
                    .join(".env")
                    .canonicalize()
                    .unwrap()
            ),
        );
    }

    #[test]
    fn falls_back_to_dotenv_in_the_resource_root_and_ignores_missing_files() {
        let directory = tempfile::tempdir().unwrap();
        let executable = directory
            .path()
            .join("desktop")
            .join("travel-planner-agent.exe");
        let resource_root = directory.path().join("resources");
        std::fs::create_dir_all(executable.parent().unwrap()).unwrap();
        std::fs::create_dir_all(&resource_root).unwrap();
        std::fs::write(resource_root.join(".env"), "EMBED_DIMENSION=4096\n").unwrap();

        assert_eq!(
            resolve_dotenv_path(&resource_root, &executable),
            Some(resource_root.join(".env").canonicalize().unwrap()),
        );
        std::fs::remove_file(resource_root.join(".env")).unwrap();
        let project_root = Path::new(env!("CARGO_MANIFEST_DIR"))
            .ancestors()
            .nth(3)
            .unwrap();
        let project_dotenv = project_root.join(".env");
        assert_eq!(
            resolve_dotenv_path(&resource_root, &executable),
            project_dotenv
                .is_file()
                .then(|| project_dotenv.canonicalize().unwrap()),
        );
    }

    #[test]
    fn falls_back_to_project_root_dotenv_for_development_release_resources() {
        let directory = tempfile::tempdir().unwrap();
        let executable = directory
            .path()
            .join("target")
            .join("release")
            .join("travel-planner-agent.exe");
        let resource_root = executable.parent().unwrap().to_path_buf();
        std::fs::create_dir_all(&resource_root).unwrap();
        let project_root = Path::new(env!("CARGO_MANIFEST_DIR"))
            .ancestors()
            .nth(3)
            .unwrap();
        let project_dotenv = project_root.join(".env");

        assert_eq!(
            resolve_dotenv_path(&resource_root, &executable),
            project_dotenv
                .is_file()
                .then(|| project_dotenv.canonicalize().unwrap()),
        );
    }

    #[test]
    fn replaces_a_stale_dotenv_path_with_the_discovered_project_dotenv() {
        let directory = tempfile::tempdir().unwrap();
        let executable = directory
            .path()
            .join("desktop")
            .join("travel-planner-agent.exe");
        let resource_root = directory.path().join("resources");
        std::fs::create_dir_all(executable.parent().unwrap()).unwrap();
        std::fs::create_dir_all(&resource_root).unwrap();
        let mut command = Command::new(PYTHON_EXECUTABLE);
        command.env("TRAVEL_PLANNER_DOTENV_PATH", "relative/missing.env");

        configure_sidecar_environment(&mut command, &resource_root, Some(&executable), None);

        let dotenv_override = command
            .get_envs()
            .find(|(key, _)| *key == std::ffi::OsStr::new("TRAVEL_PLANNER_DOTENV_PATH"))
            .map(|(_, value)| value);
        let project_root = Path::new(env!("CARGO_MANIFEST_DIR"))
            .ancestors()
            .nth(3)
            .unwrap();
        let project_dotenv = project_root.join(".env");
        let expected_dotenv = project_dotenv
            .is_file()
            .then(|| project_dotenv.canonicalize().unwrap());
        assert_eq!(
            dotenv_override,
            Some(
                expected_dotenv
                    .as_deref()
                    .map(|dotenv_path| dotenv_path.as_os_str()),
            ),
        );
    }

    #[test]
    fn kills_a_sidecar_that_exceeds_the_generation_timeout() {
        let mut command = Command::new(PYTHON_EXECUTABLE);
        command.args([
            "-c",
            "import sys, time; sys.stdin.readline(); time.sleep(5)",
        ]);

        let error = run_sidecar_command(
            command,
            PlanRequest::default(),
            Duration::from_millis(100),
            |_| {},
        )
        .unwrap_err();

        assert!(error.to_string().contains("timed out"));
    }

    #[test]
    fn allows_live_mcp_generation_budget_after_sidecar_startup() {
        assert!(GENERATION_TIMEOUT >= Duration::from_secs(420));
    }

    #[test]
    fn outer_timeout_leaves_room_for_python_deadline_fallback_to_emit() {
        assert!(GENERATION_TIMEOUT > PYTHON_GENERATION_BUDGET);
        assert!(GENERATION_TIMEOUT - PYTHON_GENERATION_BUDGET >= Duration::from_secs(60));
    }
}
