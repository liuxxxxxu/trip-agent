#[cfg(test)]
mod tests {
    use super::parse_event;

    #[test]
    fn parses_a_progress_event() {
        let event =
            parse_event(r#"{"id":"request-1","type":"progress","message":"Planning"}"#).unwrap();

        assert_eq!(event.kind, "progress");
    }
}
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct SidecarEvent {
    pub id: String,
    #[serde(rename = "type")]
    pub kind: String,
    #[serde(default)]
    pub stage: Option<String>,
    #[serde(default)]
    pub message: Option<String>,
    #[serde(default)]
    pub code: Option<String>,
    #[serde(default)]
    pub payload: Option<serde_json::Value>,
}

pub fn parse_event(line: &str) -> anyhow::Result<SidecarEvent> {
    Ok(serde_json::from_str(line)?)
}
