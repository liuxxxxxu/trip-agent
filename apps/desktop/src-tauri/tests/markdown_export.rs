use travel_planner_agent::{markdown_exporter::export_markdown, schema::PlanReport};

#[test]
fn exports_a_complete_markdown_report_file() {
    let directory = tempfile::tempdir().unwrap();
    let path = directory.path().join("exports").join("plan.md");
    let report = PlanReport {
        overview: serde_json::json!({"destination": "Hangzhou"}),
        practical_reminders: serde_json::json!(["Confirm opening hours"]),
        ..PlanReport::default()
    };

    export_markdown(&path, &report).unwrap();

    let markdown = std::fs::read_to_string(path).unwrap();
    assert!(markdown.starts_with("# \u{65c5}\u{884c}\u{8ba1}\u{5212}\n"));
    assert!(markdown.contains("## \u{884c}\u{7a0b}\u{6982}\u{89c8}"));
    assert!(markdown.contains("## \u{5b9e}\u{7528}\u{63d0}\u{9192}"));
    assert!(markdown.contains("\"destination\": \"Hangzhou\""));
    assert!(markdown.contains("\"Confirm opening hours\""));
}
