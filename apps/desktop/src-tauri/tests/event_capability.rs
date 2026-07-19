use std::path::Path;

use serde_json::Value;

#[test]
fn main_window_can_listen_for_and_unlisten_from_plan_progress_events() {
    let capability_path = Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("capabilities")
        .join("default.json");
    let capability: Value = serde_json::from_str(
        &std::fs::read_to_string(&capability_path).expect("event capability must exist"),
    )
    .expect("event capability must be valid JSON");

    assert_eq!(capability["windows"], serde_json::json!(["main"]));

    let permissions = capability["permissions"]
        .as_array()
        .expect("event capability must declare permissions");
    assert!(permissions.contains(&serde_json::json!("core:event:allow-listen")));
    assert!(permissions.contains(&serde_json::json!("core:event:allow-unlisten")));
}
