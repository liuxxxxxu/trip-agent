export interface PlanRequest {
  departure_city: string;
  destination_city: string;
  departure_date: string;
  return_date: string;
  budget_min: number;
  budget_max: number;
  preference_tags: string[];
  freeform_requirements: string;
}

export interface PlanReport {
  overview: unknown;
  transport: unknown;
  weather: unknown;
  accommodations: unknown;
  attractions: unknown;
  daily_itinerary: unknown;
  budget_estimate: unknown;
  practical_reminders: unknown;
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
  report: PlanReport;
}
