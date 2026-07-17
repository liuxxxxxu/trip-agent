#[cfg(test)]
mod tests {
    use super::PlanReport;

    #[test]
    fn report_has_empty_default_sections() {
        assert!(PlanReport::default().overview.is_null());
    }
}
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize, Default, PartialEq, Eq)]
pub struct AppConfig {
    pub llm_api_key: String,
    pub llm_base_url: String,
    pub llm_model_name: String,
    pub embedding_api_key: String,
    pub embedding_base_url: String,
    pub embedding_model_name: String,
    pub heweather_api_key: String,
    pub baidu_maps_api_key: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct PlanRequest {
    pub departure_city: String,
    pub destination_city: String,
    pub departure_date: String,
    pub return_date: String,
    pub budget_min: i64,
    pub budget_max: i64,
    pub preference_tags: Vec<String>,
    pub freeform_requirements: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default, PartialEq)]
pub struct PlanReport {
    pub overview: serde_json::Value,
    pub transport: Vec<serde_json::Value>,
    pub weather: serde_json::Value,
    pub accommodations: Vec<serde_json::Value>,
    pub attractions: Vec<serde_json::Value>,
    pub daily_itinerary: Vec<serde_json::Value>,
    pub budget_estimate: Vec<serde_json::Value>,
    pub practical_reminders: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct HistoryEntry {
    pub id: String,
    pub title: String,
    pub created_at: String,
    pub report: PlanReport,
}
