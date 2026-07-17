use std::{env, fs};

fn main() {
    let icon_path = env::var_os("OUT_DIR").unwrap();
    let icon_path = std::path::PathBuf::from(icon_path).join("fallback-icon.ico");

    // A 1x1 transparent ICO keeps Windows resource compilation working until branded assets land.
    fs::write(
        &icon_path,
        [
            0, 0, 1, 0, 1, 0, 1, 1, 0, 0, 1, 0, 32, 0, 48, 0, 0, 0, 22, 0, 0, 0, 40, 0, 0, 0, 1, 0,
            0, 0, 2, 0, 0, 0, 1, 0, 32, 0, 0, 0, 0, 0, 4, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
            0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
        ],
    )
    .unwrap();

    let config_icon_path = icon_path.to_string_lossy().replace('\\', "\\\\");
    println!("cargo:rustc-env=TAURI_CONFIG={{\"bundle\":{{\"icon\":[\"{config_icon_path}\"]}}}}");

    let attributes = tauri_build::Attributes::new()
        .windows_attributes(tauri_build::WindowsAttributes::new().window_icon_path(icon_path));
    tauri_build::try_build(attributes).unwrap();
}
