#[cfg(test)]
mod tests {
    use super::{config_template, load_config, redact_config, save_config};

    #[test]
    fn redacts_long_api_keys_but_keeps_the_last_four_characters() {
        let mut config = config_template();
        config.llm_api_key = "secret1234".to_owned();

        let redacted = redact_config(&config);

        assert!(redacted.llm_api_key.ends_with("1234"));
        assert_eq!(redacted.llm_api_key, "****1234");
    }

    #[test]
    fn saves_and_loads_configuration_from_a_new_parent_directory() {
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().join("settings").join("config.json");
        let mut config = config_template();
        config.llm_model_name = "custom-model".to_owned();

        save_config(&path, &config).unwrap();

        assert_eq!(load_config(&path).unwrap(), config);
    }

    #[test]
    fn loads_the_template_when_configuration_is_missing() {
        let directory = tempfile::tempdir().unwrap();

        assert_eq!(load_config(&directory.path().join("missing.json")).unwrap(), config_template());
    }
}
use std::{fs, path::Path};

use anyhow::Result;

use crate::schema::AppConfig;

pub fn config_template() -> AppConfig {
    AppConfig {
        llm_api_key: String::new(),
        llm_base_url: "https://api.openai.com/v1".to_owned(),
        llm_model_name: "gpt-4.1-mini".to_owned(),
        embedding_api_key: String::new(),
        embedding_base_url: "https://api.openai.com/v1".to_owned(),
        embedding_model_name: "text-embedding-3-small".to_owned(),
        heweather_api_key: String::new(),
        baidu_maps_api_key: String::new(),
    }
}

pub fn save_config(path: &Path, config: &AppConfig) -> Result<()> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    fs::write(path, serde_json::to_string_pretty(config)?)?;
    Ok(())
}

pub fn load_config(path: &Path) -> Result<AppConfig> {
    if !path.exists() {
        return Ok(config_template());
    }
    Ok(serde_json::from_str(&fs::read_to_string(path)?)?)
}

pub fn redact_config(config: &AppConfig) -> AppConfig {
    fn redact(value: &str) -> String {
        if value.len() <= 4 {
            String::new()
        } else {
            format!("****{}", &value[value.len() - 4..])
        }
    }

    AppConfig {
        llm_api_key: redact(&config.llm_api_key),
        embedding_api_key: redact(&config.embedding_api_key),
        heweather_api_key: redact(&config.heweather_api_key),
        baidu_maps_api_key: redact(&config.baidu_maps_api_key),
        ..config.clone()
    }
}
