#[test]
fn bundle_contains_the_sidecar_and_travel_guide() {
    let config: serde_json::Value = serde_json::from_str(
        &std::fs::read_to_string(
            std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("tauri.conf.json"),
        )
        .unwrap(),
    )
    .unwrap();
    let resources = &config["bundle"]["resources"];
    assert_eq!(
        resources["../../../sidecar/travel_planner_agent"],
        "sidecar/travel_planner_agent"
    );
    assert_eq!(
        resources["../../../ref_info/travel_guide.xlsx"],
        "ref_info/travel_guide.xlsx"
    );
}
