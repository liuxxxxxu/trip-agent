#[cfg(test)]
mod tests {
    use super::{config_template, load_config, merge_redacted_config, redact_config, save_config};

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

    #[test]
    fn preserves_existing_secrets_when_saving_a_redacted_form() {
        let mut existing = config_template();
        existing.llm_api_key = "secret1234".to_owned();
        let mut submitted = redact_config(&existing);
        submitted.llm_model_name = "updated-model".to_owned();

        let merged = merge_redacted_config(&existing, &submitted);

        assert_eq!(merged.llm_api_key, "secret1234");
        assert_eq!(merged.llm_model_name, "updated-model");
    }

    #[test]
    fn loads_configuration_with_utf8_bom() {
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().join("config.json");
        let mut config = config_template();
        config.llm_model_name = "openai:GLM-4.7-Flash".to_owned();
        std::fs::write(
            &path,
            format!("\u{feff}{}", serde_json::to_string(&config).unwrap()),
        )
        .unwrap();

        assert_eq!(
            load_config(&path).unwrap().llm_model_name,
            "openai:GLM-4.7-Flash"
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
    let raw = fs::read_to_string(path)?;
    Ok(serde_json::from_str(raw.trim_start_matches('\u{feff}'))?)
}

fn redact_secret(value: &str) -> String {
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

pub fn redact_config(config: &AppConfig) -> AppConfig {
    AppConfig {
        llm_api_key: redact_secret(&config.llm_api_key),
        embedding_api_key: redact_secret(&config.embedding_api_key),
        heweather_api_key: redact_secret(&config.heweather_api_key),
        baidu_maps_api_key: redact_secret(&config.baidu_maps_api_key),
        ..config.clone()
    }
}

pub fn merge_redacted_config(existing: &AppConfig, submitted: &AppConfig) -> AppConfig {
    fn merge(existing: &str, submitted: &str) -> String {
        if submitted == redact_secret(existing) {
            existing.to_owned()
        } else {
            submitted.to_owned()
        }
    }

    AppConfig {
        llm_api_key: merge(&existing.llm_api_key, &submitted.llm_api_key),
        embedding_api_key: merge(&existing.embedding_api_key, &submitted.embedding_api_key),
        heweather_api_key: merge(&existing.heweather_api_key, &submitted.heweather_api_key),
        baidu_maps_api_key: merge(&existing.baidu_maps_api_key, &submitted.baidu_maps_api_key),
        llm_base_url: submitted.llm_base_url.clone(),
        llm_model_name: submitted.llm_model_name.clone(),
        embedding_base_url: submitted.embedding_base_url.clone(),
        embedding_model_name: submitted.embedding_model_name.clone(),
    }
}
