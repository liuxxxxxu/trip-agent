use std::{
    io::{BufRead, BufReader, Read, Write},
    process::{Command, Stdio},
};

use anyhow::{anyhow, Context, Result};
use uuid::Uuid;

use crate::{
    schema::{PlanReport, PlanRequest},
    sidecar_protocol::{parse_event, SidecarEvent},
};

const PYTHON_EXECUTABLE: &str = r"D:\anaconda\envs\langchain1.2\python.exe";

pub fn generate_with_python(request: PlanRequest) -> Result<PlanReport> {
    let mut child = Command::new(PYTHON_EXECUTABLE)
        .args(["-m", "travel_planner_agent"])
        .current_dir("sidecar")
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

    let stderr = child
        .stderr
        .take()
        .context("sidecar stderr was unavailable")?;
    let stderr_reader = std::thread::spawn(move || {
        let mut output = String::new();
        BufReader::new(stderr)
            .read_to_string(&mut output)
            .map(|_| output)
    });
    let stdout = child
        .stdout
        .take()
        .context("sidecar stdout was unavailable")?;
    let mut stdout = BufReader::new(stdout);

    let terminal_result = loop {
        let mut line = String::new();
        if stdout
            .read_line(&mut line)
            .context("failed to read sidecar output")?
            == 0
        {
            break Err(anyhow!("sidecar closed stdout without a result"));
        }
        let event = parse_event(&line).context("sidecar emitted invalid JSON event")?;
        match event.kind.as_str() {
            "progress" => continue,
            "result" => break parse_result_event(&line),
            "error" => break Err(sidecar_error(event)),
            _ => continue,
        }
    };

    let status = child.wait().context("failed to wait for Python sidecar")?;
    let stderr = stderr_reader
        .join()
        .map_err(|_| anyhow!("failed to collect sidecar stderr"))??;
    terminal_result
        .with_context(|| format!("sidecar exited with status {status}; stderr: {stderr}"))
}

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
    use super::parse_result_event;

    #[test]
    fn parses_result_event_into_a_plan_report() {
        let event = r#"{"id":"req_001","type":"result","payload":{"overview":{"destination":"\u676d\u5dde","date_range":"2026-08-10 \u81f3 2026-08-12","trip_days":3,"budget_range":"1500-3000 \u5143","preference_fit":"\u9002\u5408\u8f7b\u677e\u65c5\u884c"},"transport":[],"weather":{"mode":"seasonal_guidance","summary":"\u4f7f\u7528\u5b63\u8282\u6027\u5efa\u8bae","packing_notes":[]},"accommodations":[],"attractions":[],"daily_itinerary":[],"budget_estimate":[],"practical_reminders":[]}}"#;

        let report = parse_result_event(event).unwrap();

        assert_eq!(report.overview["destination"], "\u{676d}\u{5dde}");
    }

    #[test]
    fn rejects_result_events_without_a_payload() {
        let error = parse_result_event(r#"{"id":"req_001","type":"result"}"#).unwrap_err();

        assert!(error.to_string().contains("missing payload"));
    }
}
