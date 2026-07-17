import { mount } from "@vue/test-utils";
import { describe, expect, test } from "vitest";
import PlanReportView, { reportSections } from "./PlanReportView.vue";
import type { PlanReport } from "../types";

describe("PlanReportView", () => {
  test("renders every required report section heading", () => {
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
    const wrapper = mount(PlanReportView, { props: { report } });

    expect(wrapper.get("h2").text()).toBe("旅行计划");
    expect(wrapper.findAll("h3").map((heading) => heading.text())).toEqual(reportSections.map((section) => section.title));
  });
});
