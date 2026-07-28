use travel_planner_agent::{
    markdown_exporter::export_markdown,
    schema::{AccommodationOption, Overview, PlanReport},
};

#[test]
fn markdown_export_includes_hotel_accommodation_details() {
    let directory = tempfile::tempdir().unwrap();
    let path = directory.path().join("exports").join("plan.md");
    let report = PlanReport {
        overview: Overview {
            destination: "Hangzhou".to_owned(),
            ..Overview::default()
        },
        practical_reminders: vec!["Confirm opening hours".to_owned()],
        accommodations: vec![AccommodationOption {
            name: "婀栨花閰掑簵".to_owned(),
            reason: "闈犺繎瑗挎箹锛岄€傚悎姝ヨ娓歌".to_owned(),
            location_note: "婀栨花鍟嗗湀".to_owned(),
            realtime_verified: true,
            hotel_id: "12345".to_owned(),
            price_summary: "绾?680 鍏?鏅氾紝鍚◣璐?".to_owned(),
            room_summary: "楂樼骇澶у簥鎴匡紝鍙敭".to_owned(),
            cancellation_note: "鍏ヤ綇鍓嶄竴鏃ュ彲鍏嶈垂鍙栨秷".to_owned(),
            evidence_refs: vec![],
        }],
        ..PlanReport::default()
    };

    export_markdown(&path, &report).unwrap();

    let markdown = std::fs::read_to_string(path).unwrap();
    assert!(markdown.starts_with("# \u{65c5}\u{884c}\u{8ba1}\u{5212}\n"));
    assert!(markdown.contains("## \u{884c}\u{7a0b}\u{6982}\u{89c8}"));
    assert!(markdown.contains("## \u{5b9e}\u{7528}\u{63d0}\u{9192}"));
    assert!(markdown.contains("\"destination\": \"Hangzhou\""));
    assert!(markdown.contains("\"Confirm opening hours\""));
    assert!(markdown.contains("绾?680 鍏?鏅氾紝鍚◣璐?"));
    assert!(markdown.contains("楂樼骇澶у簥鎴匡紝鍙敭"));
    assert!(markdown.contains("鍏ヤ綇鍓嶄竴鏃ュ彲鍏嶈垂鍙栨秷"));
}
