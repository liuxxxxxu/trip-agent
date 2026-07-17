use crate::{
    schema::{PlanReport, PlanRequest},
    sidecar_manager::generate_with_python,
};

#[tauri::command]
pub async fn generate_plan(request: PlanRequest) -> Result<PlanReport, String> {
    tokio::task::spawn_blocking(move || generate_with_python(request))
        .await
        .map_err(|error| format!("sidecar task failed: {error}"))?
        .map_err(|error| error.to_string())
}
