#[cfg(test)]
mod tests {
    use super::{PlanReport, PlanRequest, TransportOption, WeatherSection};
    use serde_json::json;

    #[test]
    fn plan_request_deserializes_requested_departure_time_boundaries() {
        let request: PlanRequest = serde_json::from_value(json!({
            "departure_city": "Beijing",
            "destination_city": "Shanghai",
            "departure_date": "2026-08-01",
            "return_date": "2026-08-03",
            "budget_min": 1000,
            "budget_max": 2000,
            "preference_tags": ["high-speed rail"],
            "freeform_requirements": "window seat",
            "outbound_departure_time_start": "08:00",
            "outbound_departure_time_end": "12:00",
            "return_departure_time_start": "14:00",
            "return_departure_time_end": "18:00"
        }))
        .expect("plan request should deserialize");

        assert_eq!(request.outbound_departure_time_start, "08:00");
        assert_eq!(request.outbound_departure_time_end, "12:00");
        assert_eq!(request.return_departure_time_start, "14:00");
        assert_eq!(request.return_departure_time_end, "18:00");
    }

    #[test]
    fn transport_option_round_trip_preserves_outside_requested_time_window() {
        let option: TransportOption = serde_json::from_value(json!({
            "direction": "outbound",
            "train_no": "G1",
            "departure_station": "Beijing South",
            "arrival_station": "Shanghai Hongqiao",
            "departure_time": "12:30",
            "arrival_time": "17:00",
            "duration": "04:30",
            "seat_summary": "Second class available",
            "price_summary": "553 CNY",
            "reason": "Closest available departure",
            "realtime_verified": true,
            "outside_requested_time_window": true
        }))
        .expect("transport option should deserialize");

        let serialized = serde_json::to_value(option).expect("transport option should serialize");
        assert_eq!(serialized["outside_requested_time_window"], true);
    }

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
    pub outbound_departure_time_start: String,
    pub outbound_departure_time_end: String,
    pub return_departure_time_start: String,
    pub return_departure_time_end: String,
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
    pub outside_requested_time_window: bool,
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
    #[serde(default)]
    pub image_url: String,
    #[serde(default)]
    pub image_source: String,
    #[serde(default)]
    pub image_credit: String,
    #[serde(default)]
    pub image_license: String,
    #[serde(default)]
    pub image_page_url: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct AccommodationOption {
    pub name: String,
    pub reason: String,
    #[serde(default)]
    pub location_note: String,
    #[serde(default)]
    pub realtime_verified: bool,
    #[serde(default)]
    pub hotel_id: String,
    #[serde(default)]
    pub price_summary: String,
    #[serde(default)]
    pub room_summary: String,
    #[serde(default)]
    pub cancellation_note: String,
    #[serde(default)]
    pub evidence_refs: Vec<String>,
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
    pub accommodations: Vec<AccommodationOption>,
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
    #[serde(default)]
    pub request: Option<PlanRequest>,
    pub report: PlanReport,
}
