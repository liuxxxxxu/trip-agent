pub mod config_manager;
pub mod history_store;
pub mod markdown_exporter;
pub mod schema;
pub mod sidecar_protocol;

#[cfg(debug_assertions)]
pub fn run() {
    panic!("debug desktop builds require the Tauri build script");
}

#[cfg(not(debug_assertions))]
pub fn run() {
    tauri::Builder::default()
        .run(tauri::generate_context!("tauri.conf.json"))
        .expect("failed to run Travel Planner Agent");
}
