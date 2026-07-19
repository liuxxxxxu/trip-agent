import { mount } from "@vue/test-utils";
import { describe, expect, test } from "vitest";
import PlanReportView, { reportSections } from "./PlanReportView.vue";
import type { PlanReport } from "../types";

describe("PlanReportView", () => {
  test("renders every required report section heading", () => {
    const report: PlanReport = {
      overview: {
        destination: "Shanghai",
        date_range: "2026-08-01 to 2026-08-03",
        trip_days: 3,
        budget_range: "2000-4000",
        preference_fit: "Culture and food first",
      },
      transport: [
        {
          direction: "outbound",
          train_no: "G1",
          departure_station: "Beijing South",
          arrival_station: "Shanghai Hongqiao",
          departure_time: "08:00",
          arrival_time: "12:30",
          duration: "4h 30m",
          seat_summary: "Second class available",
          price_summary: "About 553 CNY",
          reason: "Good daytime arrival",
          realtime_verified: false,
        },
      ],
      weather: {
        mode: "seasonal_guidance",
        summary: "Hot and humid summer weather.",
        packing_notes: ["Light clothing", "Rain gear"],
      },
      accommodations: [],
      attractions: [],
      daily_itinerary: [],
      budget_estimate: [],
      practical_reminders: [],
    };
    const wrapper = mount(PlanReportView, { props: { report } });

    expect(wrapper.get("h2").text()).toBe("旅行计划");
    expect(wrapper.findAll("h3").map((heading) => heading.text())).toEqual(reportSections.map((section) => section.title));
  });
});
