use std::{
    env,
    path::{Path, PathBuf},
};

const APP_CONFIG_DIRECTORY_NAME: &str = "local.travel-planner-agent";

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

pub fn roaming_app_config_directory() -> Option<PathBuf> {
    env::var_os("APPDATA")
        .map(PathBuf::from)
        .map(|directory| directory.join(APP_CONFIG_DIRECTORY_NAME))
}

#[cfg(test)]
mod tests {
    use super::{roaming_app_config_directory, AppPaths};

    #[test]
    fn keeps_app_owned_storage_under_the_resolved_config_directory() {
        let directory = tempfile::tempdir().unwrap();
        let paths = AppPaths::from_config_directory(directory.path());

        assert!(paths.config_file.starts_with(directory.path()));
        assert!(paths.history_directory.starts_with(directory.path()));
        assert!(paths.exports_directory.starts_with(directory.path()));
    }

    #[test]
    fn resolves_the_app_owned_roaming_config_directory() {
        let directory = tempfile::tempdir().unwrap();
        std::env::set_var("APPDATA", directory.path());

        assert_eq!(
            roaming_app_config_directory().unwrap(),
            directory.path().join("local.travel-planner-agent")
        );
    }
}
