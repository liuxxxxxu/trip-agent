use std::path::{Path, PathBuf};

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AppPaths {
    pub config_file: PathBuf,
    pub history_directory: PathBuf,
    pub exports_directory: PathBuf,
}

impl AppPaths {
    pub fn from_config_directory(directory: &Path) -> Self {
        Self {
            config_file: directory.join("config.json"),
            history_directory: directory.join("history"),
            exports_directory: directory.join("exports"),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::AppPaths;

    #[test]
    fn keeps_app_owned_storage_under_the_resolved_config_directory() {
        let directory = tempfile::tempdir().unwrap();
        let paths = AppPaths::from_config_directory(directory.path());

        assert!(paths.config_file.starts_with(directory.path()));
        assert!(paths.history_directory.starts_with(directory.path()));
        assert!(paths.exports_directory.starts_with(directory.path()));
    }
}
