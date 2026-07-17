pub mod config_manager;
pub mod history_store;
pub mod markdown_exporter;
pub mod plan_command;
pub mod schema;
pub mod sidecar_manager;
pub mod sidecar_protocol;

use std::path::Path;

use config_manager::{
    config_template, load_config as load_config_file, save_config as save_config_file,
};
use history_store::{
    list_history as list_history_files, open_history_report as open_history_report_file,
};
use markdown_exporter::export_markdown as export_markdown_file;
use schema::{AppConfig, HistoryEntry, PlanReport};

#[tauri::command]
fn load_config_template() -> AppConfig {
    config_template()
}

#[tauri::command]
fn save_config(path: String, config: AppConfig) -> Result<(), String> {
    save_config_file(Path::new(&path), &config).map_err(|error| error.to_string())
}

#[tauri::command]
fn load_config(path: String) -> Result<AppConfig, String> {
    load_config_file(Path::new(&path)).map_err(|error| error.to_string())
}

#[tauri::command]
fn list_history(directory: String) -> Result<Vec<HistoryEntry>, String> {
    list_history_files(Path::new(&directory)).map_err(|error| error.to_string())
}

#[tauri::command]
fn open_history_report(directory: String, id: String) -> Result<PlanReport, String> {
    open_history_report_file(Path::new(&directory), &id).map_err(|error| error.to_string())
}

#[tauri::command]
fn export_markdown(path: String, report: PlanReport) -> Result<(), String> {
    export_markdown_file(Path::new(&path), &report).map_err(|error| error.to_string())
}

#[cfg(test)]
mod tests {
    use crate::{load_config_template, save_config};

    #[test]
    fn command_handlers_delegate_to_storage_utilities() {
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().join("config.json");
        let config = load_config_template();
        save_config(path.to_string_lossy().to_string(), config.clone()).unwrap();
        assert_eq!(
            crate::load_config(path.to_string_lossy().to_string()).unwrap(),
            config
        );
    }
}

pub fn run() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![
            load_config_template,
            save_config,
            load_config,
            list_history,
            open_history_report,
            export_markdown,
            plan_command::generate_plan,
        ])
        .run(tauri::generate_context!("tauri.conf.json"))
        .expect("failed to run Travel Planner Agent");
}
