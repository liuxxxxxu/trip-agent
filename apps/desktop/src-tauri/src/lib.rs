pub mod app_paths;
pub mod config_manager;
pub mod history_store;
pub mod markdown_exporter;
pub mod plan_command;
pub mod schema;
pub mod sidecar_manager;
pub mod sidecar_protocol;

use app_paths::{roaming_app_config_directory, AppPaths};
use config_manager::{
    load_config as load_config_file, merge_redacted_config, redact_config,
    save_config as save_config_file,
};
use history_store::{
    delete_history_report, history_title, list_history as list_history_files,
    open_history_report as open_history_report_file, save_report,
};
use markdown_exporter::export_markdown as export_markdown_file;
use schema::{AppConfig, HistoryEntry, PlanReport, PlanRequest};
use tauri::Manager;

pub(crate) fn app_paths(app: &tauri::AppHandle) -> Result<AppPaths, String> {
    if let Some(directory) = roaming_app_config_directory() {
        return Ok(AppPaths::from_config_directory(&directory));
    }
    let directory = app
        .path()
        .app_config_dir()
        .map_err(|error| format!("failed to resolve app config directory: {error}"))?;
    Ok(AppPaths::from_config_directory(&directory))
}

#[tauri::command]
fn save_config(app: tauri::AppHandle, config: AppConfig) -> Result<AppConfig, String> {
    let path = app_paths(&app)?.config_file;
    let existing = load_config_file(&path).map_err(|error| error.to_string())?;
    let merged = merge_redacted_config(&existing, &config);
    save_config_file(&path, &merged).map_err(|error| error.to_string())?;
    Ok(redact_config(&merged))
}

#[tauri::command]
fn load_config(app: tauri::AppHandle) -> Result<AppConfig, String> {
    load_config_file(&app_paths(&app)?.config_file)
        .map(|config| redact_config(&config))
        .map_err(|error| error.to_string())
}

#[tauri::command]
fn list_history(app: tauri::AppHandle) -> Result<Vec<HistoryEntry>, String> {
    list_history_files(&app_paths(&app)?.history_directory).map_err(|error| error.to_string())
}

#[tauri::command]
fn open_history_report(app: tauri::AppHandle, id: String) -> Result<PlanReport, String> {
    open_history_report_file(&app_paths(&app)?.history_directory, &id)
        .map_err(|error| error.to_string())
}

#[tauri::command]
fn delete_history(app: tauri::AppHandle, id: String) -> Result<(), String> {
    delete_history_report(&app_paths(&app)?.history_directory, &id)
        .map_err(|error| error.to_string())
}

#[tauri::command]
fn save_history(
    app: tauri::AppHandle,
    report: PlanReport,
    request: PlanRequest,
) -> Result<HistoryEntry, String> {
    let title = history_title(&request, &report);
    save_report(&app_paths(&app)?.history_directory, &title, &request, &report)
        .map_err(|error| error.to_string())
}

#[tauri::command]
fn export_markdown(app: tauri::AppHandle, id: String, report: PlanReport) -> Result<(), String> {
    let id = uuid::Uuid::parse_str(&id).map_err(|_| format!("invalid export id: {id}"))?;
    let path = app_paths(&app)?.exports_directory.join(format!("{id}.md"));
    export_markdown_file(&path, &report).map_err(|error| error.to_string())
}
//后端注册给前端用的命令
pub fn run() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![
            save_config,
            load_config,
            list_history,
            open_history_report,
            delete_history,
            save_history,
            export_markdown,
            plan_command::generate_plan,
        ])
        .run(tauri::generate_context!("tauri.conf.json"))
        .expect("failed to run Travel Planner Agent");
}
