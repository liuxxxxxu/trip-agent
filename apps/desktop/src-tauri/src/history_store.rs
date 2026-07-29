use std::{fs, path::Path};

use anyhow::{anyhow, Result};
use chrono::{NaiveDate, Utc};
use uuid::Uuid;

use crate::schema::{HistoryEntry, PlanReport, PlanRequest};

pub fn history_title(request: &PlanRequest, report: &PlanReport) -> String {
    let departure = request.departure_city.trim();
    let destination = request.destination_city.trim();
    let start_date = request.departure_date.trim();
    let end_date = request.return_date.trim();

    if !departure.is_empty()
        && !destination.is_empty()
        && !start_date.is_empty()
        && !end_date.is_empty()
    {
        let (days, nights) =
            trip_duration(start_date, end_date).unwrap_or_else(|| fallback_duration(report));
        return format!(
            "{departure} To {destination} · {start_date} 至 {end_date}（{days}天{nights}晚）"
        );
    }

    fallback_history_title(report)
}

fn trip_duration(start_date: &str, end_date: &str) -> Option<(i64, i64)> {
    let start = NaiveDate::parse_from_str(start_date, "%Y-%m-%d").ok()?;
    let end = NaiveDate::parse_from_str(end_date, "%Y-%m-%d").ok()?;
    let days = end.signed_duration_since(start).num_days() + 1;
    if days < 1 {
        return None;
    }
    Some((days, days.saturating_sub(1)))
}

fn fallback_duration(report: &PlanReport) -> (i64, i64) {
    let days = if report.overview.trip_days > 0 {
        report.overview.trip_days
    } else {
        1
    };
    (days, days.saturating_sub(1))
}

fn fallback_history_title(report: &PlanReport) -> String {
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

pub fn save_report(
    directory: &Path,
    title: &str,
    request: &PlanRequest,
    report: &PlanReport,
) -> Result<HistoryEntry> {
    fs::create_dir_all(directory)?;
    let entry = HistoryEntry {
        id: Uuid::new_v4().to_string(),
        title: title.to_owned(),
        created_at: Utc::now().to_rfc3339(),
        request: Some(request.clone()),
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

#[cfg(test)]
mod tests {
    use super::{
        delete_history_report, history_title, list_history, open_history_report, save_report,
    };
    use crate::schema::{Overview, PlanReport, PlanRequest};

    #[test]
    fn lists_a_saved_report() {
        let directory = tempfile::tempdir().unwrap();
        let report = PlanReport::default();

        let request = PlanRequest::default();
        let entry = save_report(directory.path(), "Weekend in Shanghai", &request, &report).unwrap();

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
        let request = PlanRequest::default();
        save_report(directory.path(), "Weekend in Shanghai", &request, &report).unwrap();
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
        let request = PlanRequest::default();
        let entry = save_report(directory.path(), "Weekend in Shanghai", &request, &report).unwrap();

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
    fn builds_history_titles_from_request_route_dates_and_duration() {
        let request = PlanRequest {
            departure_city: "A".to_owned(),
            destination_city: "B".to_owned(),
            departure_date: "2026-07-31".to_owned(),
            return_date: "2026-08-03".to_owned(),
            ..PlanRequest::default()
        };

        assert_eq!(
            history_title(&request, &PlanReport::default()),
            "A To B · 2026-07-31 至 2026-08-03（4天3晚）"
        );
    }

    #[test]
    fn falls_back_to_report_title_when_request_route_is_incomplete() {
        let report = PlanReport {
            overview: Overview {
                destination: "杭州".to_owned(),
                date_range: "2026-08-10 至 2026-08-12".to_owned(),
                ..Overview::default()
            },
            ..PlanReport::default()
        };

        assert_eq!(
            history_title(&PlanRequest::default(), &report),
            "杭州 · 2026-08-10 至 2026-08-12"
        );
    }
}
