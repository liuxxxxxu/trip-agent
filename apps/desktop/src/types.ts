export interface PlanRequest {
  departure_city: string;
  destination_city: string;
  departure_date: string;
  return_date: string;
  outbound_departure_time_start: string;
  outbound_departure_time_end: string;
  return_departure_time_start: string;
  return_departure_time_end: string;
  budget_min: number;
  budget_max: number;
  preference_tags: string[];
  freeform_requirements: string;
}

export interface PlanReport {
  overview: Overview;
  transport: TransportOption[];
  weather: WeatherSection;
  accommodations: AccommodationOption[];
  attractions: Recommendation[];
  daily_itinerary: DayPlan[];
  budget_estimate: BudgetItem[];
  practical_reminders: string[];
}

export interface Overview {
  destination: string;
  date_range: string;
  trip_days: number;
  budget_range: string;
  preference_fit: string;
}

export interface TransportOption {
  direction: "outbound" | "return";
  train_no: string;
  departure_station: string;
  arrival_station: string;
  departure_time: string;
  arrival_time: string;
  duration: string;
  seat_summary: string;
  price_summary: string;
  reason: string;
  realtime_verified: boolean;
  outside_requested_time_window: boolean;
}

export interface WeatherSection {
  mode: "real_forecast" | "seasonal_guidance" | "unavailable";
  summary: string;
  packing_notes: string[];
}

export interface Recommendation {
  name: string;
  reason: string;
  location_note: string;
  realtime_verified: boolean;
  image_url: string;
  image_source: string;
  image_credit: string;
  image_license: string;
  image_page_url: string;
}

export interface AccommodationOption {
  name: string;
  reason: string;
  location_note: string;
  realtime_verified: boolean;
  hotel_id: string;
  price_summary: string;
  room_summary: string;
  cancellation_note: string;
  evidence_refs?: string[];
}

export interface DayPlan {
  day: number;
  date: string;
  morning: string;
  afternoon: string;
  evening: string;
  notes: string[];
}

export interface BudgetItem {
  category: string;
  min_amount: number;
  max_amount: number;
  note: string;
}

export interface ProgressUpdate {
  stage: string;
  message: string;
}

export interface AppConfig {
  llm_api_key: string;
  llm_base_url: string;
  llm_model_name: string;
  embedding_api_key: string;
  embedding_base_url: string;
  embedding_model_name: string;
  heweather_api_key: string;
  baidu_maps_api_key: string;
}

export interface HistoryEntry {
  id: string;
  title: string;
  created_at: string;
  request?: PlanRequest;
  report: PlanReport;
}
