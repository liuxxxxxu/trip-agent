use crate::{
    app_paths,
    schema::{PlanReport, PlanRequest},
    sidecar_manager::generate_with_python_for_app,
};
use tauri::{Emitter, Manager};

#[tauri::command]
pub async fn generate_plan(
    app: tauri::AppHandle,
    request: PlanRequest,
) -> Result<PlanReport, String> {
    let config_path = app_paths(&app)?.config_file;
    let resource_dir = app.path().resource_dir().ok();
    let progress_app = app.clone();
    tokio::task::spawn_blocking(move || {
        generate_with_python_for_app(
            request,
            resource_dir.as_deref(),
            Some(&config_path),
            move |event| {
                let _ = progress_app.emit("plan-progress", event);
            },
        )
    })
    .await
    .map_err(|error| format!("sidecar task failed: {error}"))?
    .map_err(|error| error.to_string())
}
