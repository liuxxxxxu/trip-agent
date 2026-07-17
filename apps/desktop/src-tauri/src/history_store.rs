#[cfg(test)]
mod tests {
    use crate::schema::PlanReport;
    use super::{list_history, open_history_report, save_report};

    #[test]
    fn lists_a_saved_report() {
        let directory = tempfile::tempdir().unwrap();
        let report = PlanReport::default();

        let entry = save_report(directory.path(), "Weekend in Shanghai", &report).unwrap();

        let reports = list_history(directory.path()).unwrap();
        assert_eq!(reports.len(), 1);
        assert_eq!(open_history_report(directory.path(), &entry.id).unwrap(), report);
    }
}
use std::{fs, path::Path};

use anyhow::{anyhow, Result};
use chrono::Utc;
use uuid::Uuid;

use crate::schema::{HistoryEntry, PlanReport};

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
        .filter(|path| path.extension().is_some_and(|extension| extension == "json"))
        .map(|path| Ok(serde_json::from_str(&fs::read_to_string(path)?)?))
        .collect::<Result<Vec<HistoryEntry>>>()?;
    entries.sort_by(|left, right| right.created_at.cmp(&left.created_at));
    Ok(entries)
}

pub fn open_history_report(directory: &Path, id: &str) -> Result<PlanReport> {
    let path = directory.join(format!("{id}.json"));
    if !path.exists() {
        return Err(anyhow!("history report not found: {id}"));
    }
    Ok(serde_json::from_str::<HistoryEntry>(&fs::read_to_string(path)?)?.report)
}
