import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, test, vi } from "vitest";
import App from "./App.vue";
import PlannerForm from "./components/PlannerForm.vue";
import type { AppConfig, PlanReport, PlanRequest } from "./types";

const api = vi.hoisted(() => ({
  deleteHistory: vi.fn(),
  exportMarkdown: vi.fn(),
  generatePlan: vi.fn(),
  listHistory: vi.fn(),
  loadConfig: vi.fn(),
  onPlanProgress: vi.fn(),
  openHistoryReport: vi.fn(),
  saveConfig: vi.fn(),
  saveHistory: vi.fn(),
}));

vi.mock("./api/tauri", () => api);

const config: AppConfig = {
  llm_api_key: "",
  llm_base_url: "",
  llm_model_name: "",
  embedding_api_key: "",
  embedding_base_url: "",
  embedding_model_name: "",
  heweather_api_key: "",
  baidu_maps_api_key: "",
};

const report = {
  overview: {
    destination: "杭州",
    date_range: "2026-08-10 至 2026-08-12",
    trip_days: 3,
    budget_range: "1500-3000 元",
    preference_fit: "轻松",
  },
  transport: [],
  weather: { mode: "unavailable", summary: "不可用", packing_notes: [] },
  accommodations: [],
  attractions: [],
  daily_itinerary: [],
  budget_estimate: [],
  practical_reminders: [],
} satisfies PlanReport;

const request: PlanRequest = {
  departure_city: "上海",
  destination_city: "杭州",
  departure_date: "2026-08-10",
  return_date: "2026-08-12",
  outbound_departure_time_start: "08:00",
  outbound_departure_time_end: "12:00",
  return_departure_time_start: "14:00",
  return_departure_time_end: "19:00",
  budget_min: 1500,
  budget_max: 3000,
  preference_tags: ["轻松"],
  freeform_requirements: "",
};

describe("App", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.deleteHistory.mockResolvedValue(undefined);
    api.loadConfig.mockResolvedValue(config);
    api.listHistory.mockResolvedValue([]);
    api.onPlanProgress.mockResolvedValue(() => undefined);
    api.generatePlan.mockResolvedValue(report);
    api.saveHistory.mockResolvedValue({
      id: "6d83e652-2f80-44da-8834-e2dd91fabd90",
      title: "杭州 · 2026-08-10 至 2026-08-12",
      created_at: "2026-07-18T00:00:00Z",
      report,
    });
  });

  test("saves a generated report and refreshes history", async () => {
    const wrapper = mount(App);
    await flushPromises();

    wrapper.findComponent(PlannerForm).vm.$emit("submit-plan", request);
    await flushPromises();

    expect(api.saveHistory).toHaveBeenCalledWith(report);
    expect(api.listHistory).toHaveBeenCalledOnce();
  });

  test("deletes a history entry and refreshes the list", async () => {
    const historyEntry = {
      id: "6d83e652-2f80-44da-8834-e2dd91fabd90",
      title: "Hangzhou · 2026-08-10 to 2026-08-12",
      created_at: "2026-07-18T00:00:00Z",
      report,
    };
    api.listHistory.mockResolvedValueOnce([historyEntry]).mockResolvedValueOnce([]);
    const wrapper = mount(App);
    await flushPromises();

    await wrapper.get("#history-tab").trigger("click");
    await flushPromises();
    await wrapper.get('[data-testid="delete-history"]').trigger("click");
    await flushPromises();

    expect(api.deleteHistory).toHaveBeenCalledWith(historyEntry.id);
    expect(api.listHistory).toHaveBeenCalledTimes(2);
  });

  test("applies the Pipi reference image as the app background", async () => {
    const wrapper = mount(App);
    await flushPromises();

    expect(wrapper.get(".app-shell").attributes("style")).toContain("--app-bg-image");
    expect(wrapper.get(".app-shell").attributes("style")).toContain("Pipi");
  });
});
