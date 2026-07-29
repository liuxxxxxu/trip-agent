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
    vi.spyOn(window, "confirm").mockReturnValue(true);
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

  test("shows the generated report before history persistence finishes", async () => {
    api.saveHistory.mockReturnValueOnce(new Promise<unknown>(() => {}));
    const wrapper = mount(App);
    await flushPromises();

    wrapper.findComponent(PlannerForm).vm.$emit("submit-plan", request);
    await flushPromises();

    expect(wrapper.text()).toContain(report.overview.destination);
    expect(wrapper.findComponent(PlannerForm).exists()).toBe(false);
    expect(wrapper.get('[data-testid="plan-criteria-summary"]').isVisible()).toBe(true);
    expect(api.saveHistory).toHaveBeenCalledWith(report, request);
    expect(api.listHistory).not.toHaveBeenCalled();
  });

  test("starts on a centered planning canvas before a report exists", async () => {
    const wrapper = mount(App);
    await flushPromises();

    expect(wrapper.get('[data-testid="planner-input-canvas"]').isVisible()).toBe(true);
    expect(wrapper.get('[data-testid="planner-empty-state"]').text()).toContain("交通");
    expect(wrapper.find('[data-testid="plan-criteria-summary"]').exists()).toBe(false);
  });

  test("collapses input into a criteria summary after generation", async () => {
    const wrapper = mount(App);
    await flushPromises();

    wrapper.findComponent(PlannerForm).vm.$emit("submit-plan", request);
    await flushPromises();

    expect(wrapper.get('[data-testid="plan-criteria-summary"]').text()).toContain("上海 → 杭州");
    expect(wrapper.get('[data-testid="plan-criteria-summary"]').text()).toContain("2026-08-10 至 2026-08-12");
    expect(wrapper.get('[data-testid="planner-report-canvas"]').isVisible()).toBe(true);
    expect(wrapper.find('[data-testid="planner-input-canvas"]').exists()).toBe(false);
  });

  test("reopens the planner form from the generated criteria summary", async () => {
    const wrapper = mount(App);
    await flushPromises();

    wrapper.findComponent(PlannerForm).vm.$emit("submit-plan", request);
    await flushPromises();
    await wrapper.get('[data-testid="edit-plan-request"]').trigger("click");
    await flushPromises();

    expect(wrapper.get('[data-testid="planner-input-canvas"]').isVisible()).toBe(true);
    expect(wrapper.get('[data-testid="planner-report-canvas"]').isVisible()).toBe(true);
    const cityInputs = wrapper.findComponent(PlannerForm).findAll('input[autocomplete="address-level2"]');
    expect((cityInputs[0].element as HTMLInputElement).value).toBe("上海");
    expect((cityInputs[1].element as HTMLInputElement).value).toBe("杭州");
  });

  test("restores a history request and keeps the planner editable", async () => {
    const historyEntry = {
      id: "6d83e652-2f80-44da-8834-e2dd91fabd90",
      title: "History entry",
      created_at: "2026-07-18T00:00:00Z",
      request,
      report,
    };
    api.listHistory.mockResolvedValueOnce([historyEntry]);
    const wrapper = mount(App);
    await flushPromises();

    await wrapper.get("#history-tab").trigger("click");
    await flushPromises();
    await wrapper.get('[data-testid="open-history"]').trigger("click");
    await flushPromises();

    expect(wrapper.find('[data-testid="planner-input-canvas"]').exists()).toBe(false);
    expect(wrapper.get('[data-testid="planner-report-canvas"]').isVisible()).toBe(true);
    expect(wrapper.get('[data-testid="plan-criteria-summary"]').text()).toContain("上海 → 杭州");
  });

  test("can start a fresh itinerary after opening a history report", async () => {
    const historyEntry = {
      id: "6d83e652-2f80-44da-8834-e2dd91fabd90",
      title: "History entry",
      created_at: "2026-07-18T00:00:00Z",
      request,
      report,
    };
    api.listHistory.mockResolvedValueOnce([historyEntry]);
    const wrapper = mount(App);
    await flushPromises();

    await wrapper.get("#history-tab").trigger("click");
    await flushPromises();
    await wrapper.get('[data-testid="open-history"]').trigger("click");
    await flushPromises();
    await wrapper.get('[data-testid="edit-plan-request"]').trigger("click");
    await flushPromises();
    await wrapper.get('[data-testid="new-plan-request"]').trigger("click");
    await flushPromises();

    expect(wrapper.find('[data-testid="planner-report-canvas"]').exists()).toBe(false);
    expect(wrapper.get('[data-testid="planner-input-canvas"]').isVisible()).toBe(true);
  });

  test("shows an immediate startup progress message while generation begins", async () => {
    api.generatePlan.mockReturnValueOnce(new Promise<PlanReport>(() => {}));
    const wrapper = mount(App);
    await flushPromises();

    wrapper.findComponent(PlannerForm).vm.$emit("submit-plan", request);
    await flushPromises();

    expect(wrapper.text()).toContain("正在启动旅行规划服务");
    expect(wrapper.text()).not.toContain("正在整理路线、预算和出行提醒");
  });

  test("deletes a history entry without reloading the full list", async () => {
    const historyEntry = {
      id: "6d83e652-2f80-44da-8834-e2dd91fabd90",
      title: "History entry",
      created_at: "2026-07-18T00:00:00Z",
      report,
    };
    api.listHistory.mockResolvedValueOnce([historyEntry]);
    const wrapper = mount(App);
    await flushPromises();

    await wrapper.get("#history-tab").trigger("click");
    await flushPromises();
    await wrapper.get('[data-testid="delete-history"]').trigger("click");
    await flushPromises();

    expect(api.deleteHistory).toHaveBeenCalledWith(historyEntry.id);
    expect(api.listHistory).toHaveBeenCalledTimes(1);
    expect(wrapper.text()).not.toContain(historyEntry.title);
  });

  test("does not delete a history entry when deletion is not confirmed", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    const historyEntry = {
      id: "6d83e652-2f80-44da-8834-e2dd91fabd90",
      title: "Confirmation test entry",
      created_at: "2026-07-18T00:00:00Z",
      report,
    };
    api.listHistory.mockResolvedValueOnce([historyEntry]);
    const wrapper = mount(App);
    await flushPromises();

    await wrapper.get("#history-tab").trigger("click");
    await flushPromises();
    await wrapper.get('[data-testid="delete-history"]').trigger("click");
    await flushPromises();

    expect(confirm).toHaveBeenCalledOnce();
    expect(api.deleteHistory).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain(historyEntry.title);
  });

  test("keeps a history entry and shows an error when deletion fails", async () => {
    const historyEntry = {
      id: "6d83e652-2f80-44da-8834-e2dd91fabd90",
      title: "Failed deletion test entry",
      created_at: "2026-07-18T00:00:00Z",
      report,
    };
    api.listHistory.mockResolvedValueOnce([historyEntry]);
    api.deleteHistory.mockRejectedValueOnce(new Error("disk unavailable"));
    const wrapper = mount(App);
    await flushPromises();

    await wrapper.get("#history-tab").trigger("click");
    await flushPromises();
    await wrapper.get('[data-testid="delete-history"]').trigger("click");
    await flushPromises();

    expect(wrapper.text()).toContain(historyEntry.title);
    expect(wrapper.get('[role="alert"]').text()).toContain("delete history failed");
  });

  test("disables a history entry delete button while deletion is in flight", async () => {
    const historyEntry = {
      id: "6d83e652-2f80-44da-8834-e2dd91fabd90",
      title: "In-flight deletion test entry",
      created_at: "2026-07-18T00:00:00Z",
      report,
    };
    let resolveDelete: (() => void) | undefined;
    api.deleteHistory.mockImplementationOnce(
      () => new Promise<void>((resolve) => { resolveDelete = resolve; }),
    );
    api.listHistory.mockResolvedValueOnce([historyEntry]).mockResolvedValueOnce([]);
    const wrapper = mount(App);
    await flushPromises();

    await wrapper.get("#history-tab").trigger("click");
    await flushPromises();
    const deleteButton = wrapper.get('[data-testid="delete-history"]');
    await deleteButton.trigger("click");
    await flushPromises();

    expect(deleteButton.attributes("disabled")).toBeDefined();
    await deleteButton.trigger("click");
    expect(api.deleteHistory).toHaveBeenCalledOnce();

    resolveDelete?.();
    await flushPromises();
  });

  test("applies the Pipi reference image as the app background", async () => {
    const wrapper = mount(App);
    await flushPromises();

    expect(wrapper.get(".app-shell").attributes("style")).toContain("--app-bg-image");
    expect(wrapper.get(".app-shell").attributes("style")).toContain("Pipi");
  });
});
