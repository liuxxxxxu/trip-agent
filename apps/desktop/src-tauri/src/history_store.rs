#[cfg(test)]
mod tests {
    use super::{
        delete_history_report, history_title, list_history, open_history_report, save_report,
    };
    use crate::schema::{Overview, PlanReport};

    #[test]
    fn lists_a_saved_report() {
        let directory = tempfile::tempdir().unwrap();
        let report = PlanReport::default();

        let entry = save_report(directory.path(), "Weekend in Shanghai", &report).unwrap();

        let reports = list_history(directory.path()).unwrap();
        assert_eq!(reports.len(), 1);
        assert_eq!(
            open_history_report(directory.path(), &entry.id).unwrap(),
            report
        );
    }

    #[test]
    fn ignores_malformed_json_entries_when_listing_history() {
        let directory = tempfile::tempdir().unwrap();
        let report = PlanReport::default();
        save_report(directory.path(), "Weekend in Shanghai", &report).unwrap();
        std::fs::write(directory.path().join("unrelated.json"), "not json").unwrap();

        assert_eq!(list_history(directory.path()).unwrap().len(), 1);
    }

    #[test]
    fn rejects_non_uuid_history_ids_before_accessing_the_filesystem() {
        let directory = tempfile::tempdir().unwrap();

        let error = open_history_report(directory.path(), "../config").unwrap_err();

        assert!(error.to_string().contains("invalid history report id"));
    }

    #[test]
    fn deletes_a_saved_report() {
        let directory = tempfile::tempdir().unwrap();
        let report = PlanReport::default();
        let entry = save_report(directory.path(), "Weekend in Shanghai", &report).unwrap();

        delete_history_report(directory.path(), &entry.id).unwrap();

        assert_eq!(list_history(directory.path()).unwrap().len(), 0);
        assert!(open_history_report(directory.path(), &entry.id).is_err());
    }

    #[test]
    fn rejects_non_uuid_history_ids_before_deleting_files() {
        let directory = tempfile::tempdir().unwrap();

        let error = delete_history_report(directory.path(), "../config").unwrap_err();

        assert!(error.to_string().contains("invalid history report id"));
    }

    #[test]
    fn builds_history_titles_from_destination_and_dates() {
        let report = PlanReport {
            overview: Overview {
                destination: "杭州".to_owned(),
                date_range: "2026-08-10 至 2026-08-12".to_owned(),
                ..Overview::default()
            },
            ..PlanReport::default()
        };

        assert_eq!(history_title(&report), "杭州 · 2026-08-10 至 2026-08-12");
    }
}
use std::{fs, path::Path};

use anyhow::{anyhow, Result};
use chrono::Utc;
use uuid::Uuid;

use crate::schema::{HistoryEntry, PlanReport};

pub fn history_title(report: &PlanReport) -> String {
    if report.overview.destination.is_empty() {
        return "Travel plan".to_owned();
    }
    if report.overview.date_range.is_empty() {
        report.overview.destination.clone()
    } else {
        format!(
            "{} · {}",
            report.overview.destination, report.overview.date_range
        )
    }
}

pub fn save_report(directory: &Path, title: &str, report: &PlanReport) -> Result<HistoryEntry> {
    fs::create_dir_all(directory)?;
    let entry = HistoryEntry {
        id: Uuid::new_v4().to_string(),
        title: title.to_owned(),
        created_at: Utc::now().to_rfc3339(),
        report: report.clone(),
    };
    fs::write(
        directory.join(format!("{}.json", entry.id)),
        serde_json::to_string_pretty(&entry)?,
    )?;
    Ok(entry)
}

pub fn list_history(directory: &Path) -> Result<Vec<HistoryEntry>> {
    if !directory.exists() {
        return Ok(Vec::new());
    }

    let mut entries = fs::read_dir(directory)?
        .filter_map(|result| result.ok())
        .map(|entry| entry.path())
        .filter(|path| {
            path.extension()
                .is_some_and(|extension| extension == "json")
        })
        .filter_map(|path| {
            fs::read_to_string(path)
                .ok()
                .and_then(|contents| serde_json::from_str(&contents).ok())
        })
        .collect::<Vec<HistoryEntry>>();
    entries.sort_by(|left, right| right.created_at.cmp(&left.created_at));
    Ok(entries)
}

pub fn open_history_report(directory: &Path, id: &str) -> Result<PlanReport> {
    let id = Uuid::parse_str(id).map_err(|_| anyhow!("invalid history report id: {id}"))?;
    let path = directory.join(format!("{id}.json"));
    if !path.exists() {
        return Err(anyhow!("history report not found: {id}"));
    }
    Ok(serde_json::from_str::<HistoryEntry>(&fs::read_to_string(path)?)?.report)
}

pub fn delete_history_report(directory: &Path, id: &str) -> Result<()> {
    let id = Uuid::parse_str(id).map_err(|_| anyhow!("invalid history report id: {id}"))?;
    let path = directory.join(format!("{id}.json"));
    if !path.exists() {
        return Err(anyhow!("history report not found: {id}"));
    }
    fs::remove_file(path)?;
    Ok(())
}
