#[cfg(test)]
mod tests {
    use super::{export_markdown, report_to_markdown};
    use crate::schema::{PlanReport, TransportOption};

    #[test]
    fn includes_the_itinerary_overview_heading() {
        let markdown = report_to_markdown(&PlanReport::default());

        assert!(markdown.contains("## \u{884c}\u{7a0b}\u{6982}\u{89c8}"));
    }

    #[test]
    fn exports_array_shaped_sidecar_sections_as_json() {
        let report = PlanReport {
            transport: vec![TransportOption {
                train_no: "G1".to_owned(),
                ..TransportOption::default()
            }],
            practical_reminders: vec!["bring passport".to_owned()],
            ..PlanReport::default()
        };
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().join("plan.md");
        export_markdown(&path, &report).unwrap();
        let markdown = std::fs::read_to_string(path).unwrap();
        assert!(markdown.contains("\"train_no\": \"G1\""));
        assert!(markdown.contains("\"bring passport\""));
    }
}
use std::{fs, path::Path};

use anyhow::Result;

use crate::schema::{AccommodationOption, PlanReport};

fn section(title: &str, value: &impl serde::Serialize) -> String {
    let body = serde_json::to_string_pretty(value).unwrap_or_else(|_| "null".to_owned());
    format!("## {title}\n\n```json\n{body}\n```\n\n")
}

fn accommodations_section(accommodations: &[AccommodationOption]) -> String {
    let mut lines = vec![
        format!("## {}", "\u{4f4f}\u{5bbf}\u{5efa}\u{8bae}"),
        String::new(),
    ];

    for item in accommodations {
        lines.push(format!("### {}", item.name));
        if !item.location_note.is_empty() {
            lines.push(format!("- \u{4f4d}\u{7f6e}\u{ff1a}{}", item.location_note));
        }
        if !item.room_summary.is_empty() {
            lines.push(format!("- \u{623f}\u{578b}\u{ff1a}{}", item.room_summary));
        }
        if !item.price_summary.is_empty() {
            lines.push(format!("- \u{4ef7}\u{683c}\u{ff1a}{}", item.price_summary));
        }
        if !item.cancellation_note.is_empty() {
            lines.push(format!(
                "- \u{9000}\u{6539}\u{ff1a}{}",
                item.cancellation_note
            ));
        }
        lines.push(format!("- \u{7406}\u{7531}\u{ff1a}{}", item.reason));
        lines.push(String::new());
    }

    format!("{}\n", lines.join("\n"))
}

pub fn report_to_markdown(report: &PlanReport) -> String {
    let mut markdown = format!("# {}\n\n", "\u{65c5}\u{884c}\u{8ba1}\u{5212}");
    markdown.push_str(&section(
        "\u{884c}\u{7a0b}\u{6982}\u{89c8}",
        &report.overview,
    ));
    markdown.push_str(&section(
        "\u{5f80}\u{8fd4}\u{4ea4}\u{901a}",
        &report.transport,
    ));
    markdown.push_str(&section(
        "\u{5929}\u{6c14}\u{4e0e}\u{884c}\u{674e}",
        &report.weather,
    ));
    markdown.push_str(&accommodations_section(&report.accommodations));
    markdown.push_str(&section(
        "\u{666f}\u{70b9}\u{5efa}\u{8bae}",
        &report.attractions,
    ));
    markdown.push_str(&section(
        "\u{6bcf}\u{65e5}\u{5b89}\u{6392}",
        &report.daily_itinerary,
    ));
    markdown.push_str(&section(
        "\u{9884}\u{7b97}\u{4f30}\u{7b97}",
        &report.budget_estimate,
    ));
    markdown.push_str(&section(
        "\u{5b9e}\u{7528}\u{63d0}\u{9192}",
        &report.practical_reminders,
    ));
    markdown
}

pub fn export_markdown(path: &Path, report: &PlanReport) -> Result<()> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    fs::write(path, report_to_markdown(report))?;
    Ok(())
}
