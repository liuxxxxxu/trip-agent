#[cfg(test)]
mod tests {
    use super::{config_template, load_config, redact_config, save_config};

    #[test]
    fn redacts_long_api_keys_but_keeps_the_last_four_characters() {
        let mut config = config_template();
        config.llm_api_key = "secret1234".to_owned();
        assert_eq!(redact_config(&config).llm_api_key, "****1234");
    }

    #[test]
    fn redacts_unicode_api_keys_without_panicking() {
        let mut config = config_template();
        config.llm_api_key = "\u{8d85}\u{957f}\u{5bc6}\u{94a5}\u{6d4b}\u{8bd5}".to_owned();
        assert_eq!(
            redact_config(&config).llm_api_key,
            "****\u{5bc6}\u{94a5}\u{6d4b}\u{8bd5}"
        );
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
        assert_eq!(
            load_config(&directory.path().join("missing.json")).unwrap(),
            config_template()
        );
    }
}

use crate::schema::AppConfig;
use anyhow::Result;
use std::{fs, path::Path};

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
        let mut characters = value.chars().rev();
        let suffix: String = characters
            .by_ref()
            .take(4)
            .collect::<Vec<_>>()
            .into_iter()
            .rev()
            .collect();
        if characters.next().is_none() {
            String::new()
        } else {
            format!("****{suffix}")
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
