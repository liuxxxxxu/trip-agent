import { describe, expect, test } from "vitest";
import { reportSections } from "./PlanReportView.vue";
import type { PlanReport } from "../types";

describe("PlanReportView", () => {
  test("renders every required report section", () => {
    const report: PlanReport = {
      overview: { title: "周末行程" },
      transport: [],
      weather: [],
      accommodations: [],
      attractions: [],
      daily_itinerary: [],
      budget_estimate: {},
      practical_reminders: [],
    };
    ["行程概览", "往返交通", "天气与行李", "住宿建议", "景点建议", "每日安排", "预算估算", "实用提醒"].forEach((heading) => {
      expect(reportSections.map((section) => section.title)).toContain(heading);
    });
  });
});
