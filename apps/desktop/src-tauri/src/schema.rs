#[cfg(test)]
mod tests {
    use super::{PlanReport, WeatherSection};

    #[test]
    fn report_has_concrete_section_contracts() {
        let report = PlanReport {
            weather: WeatherSection {
                mode: "unavailable".to_owned(),
                summary: "forecast unavailable".to_owned(),
                packing_notes: vec![],
            },
            ..PlanReport::default()
        };

        assert_eq!(report.weather.mode, "unavailable");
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

#[derive(Debug, Clone, Serialize, Deserialize, Default, PartialEq, Eq)]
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

#[derive(Debug, Clone, Serialize, Deserialize, Default, PartialEq, Eq)]
pub struct Overview {
    pub destination: String,
    pub date_range: String,
    pub trip_days: i64,
    pub budget_range: String,
    pub preference_fit: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default, PartialEq, Eq)]
pub struct TransportOption {
    pub direction: String,
    pub train_no: String,
    pub departure_station: String,
    pub arrival_station: String,
    pub departure_time: String,
    pub arrival_time: String,
    pub duration: String,
    pub seat_summary: String,
    pub price_summary: String,
    pub reason: String,
    pub realtime_verified: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default, PartialEq, Eq)]
pub struct WeatherSection {
    pub mode: String,
    pub summary: String,
    pub packing_notes: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default, PartialEq, Eq)]
pub struct Recommendation {
    pub name: String,
    pub reason: String,
    pub location_note: String,
    pub realtime_verified: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default, PartialEq, Eq)]
pub struct DayPlan {
    pub day: i64,
    pub date: String,
    pub morning: String,
    pub afternoon: String,
    pub evening: String,
    pub notes: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default, PartialEq, Eq)]
pub struct BudgetItem {
    pub category: String,
    pub min_amount: i64,
    pub max_amount: i64,
    pub note: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default, PartialEq, Eq)]
pub struct PlanReport {
    pub overview: Overview,
    pub transport: Vec<TransportOption>,
    pub weather: WeatherSection,
    pub accommodations: Vec<Recommendation>,
    pub attractions: Vec<Recommendation>,
    pub daily_itinerary: Vec<DayPlan>,
    pub budget_estimate: Vec<BudgetItem>,
    pub practical_reminders: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct HistoryEntry {
    pub id: String,
    pub title: String,
    pub created_at: String,
    pub report: PlanReport,
}
