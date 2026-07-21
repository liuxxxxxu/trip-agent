fn main() {
    let icon_path = std::path::PathBuf::from("icons").join("icon.ico");
    let attributes = tauri_build::Attributes::new()
        .windows_attributes(tauri_build::WindowsAttributes::new().window_icon_path(icon_path));
    tauri_build::try_build(attributes).unwrap();
}
