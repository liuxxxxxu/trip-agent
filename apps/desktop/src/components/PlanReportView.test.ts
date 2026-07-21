import { mount } from "@vue/test-utils";
import { describe, expect, test, vi } from "vitest";
import type { PlanReport } from "../types";
import PlanReportView from "./PlanReportView.vue";
import { needsVerification, totalBudgetRange, transportLabel } from "./report/reportPresentation";

const completeReport: PlanReport = {
  overview: {
    destination: "杭州",
    date_range: "2026-08-01 至 2026-08-02",
    trip_days: 2,
    budget_range: "1500–2500 元",
    preference_fit: "兼顾人文漫游与江南风景",
  },
  transport: [
    {
      direction: "outbound",
      train_no: "G7331",
      departure_station: "上海虹桥",
      arrival_station: "杭州东",
      departure_time: "08:00",
      arrival_time: "08:45",
      duration: "45 分钟",
      seat_summary: "二等座参考",
      price_summary: "73 元起",
      reason: "早间抵达，能完整利用第一天。",
      realtime_verified: false,
      outside_requested_time_window: false,
    },
    {
      direction: "return",
      train_no: "G7350",
      departure_station: "杭州东",
      arrival_station: "上海虹桥",
      departure_time: "19:00",
      arrival_time: "19:48",
      duration: "48 分钟",
      seat_summary: "二等座参考",
      price_summary: "73 元起",
      reason: "返程时间从容，不压缩白天行程。",
      realtime_verified: true,
      outside_requested_time_window: false,
    },
  ],
  weather: {
    mode: "seasonal_guidance",
    summary: "盛夏炎热且可能有阵雨。",
    packing_notes: ["携带遮阳帽", "准备轻便雨具"],
  },
  accommodations: [
    {
      name: "湖滨步行区酒店",
      reason: "步行可达西湖，晚间出行方便。",
      location_note: "龙翔桥地铁站附近",
      realtime_verified: true,
    },
  ],
  attractions: [
    {
      name: "西湖环湖漫步",
      reason: "适合从容感受湖山与人文景观。",
      location_note: "建议从断桥出发",
      realtime_verified: true,
    },
  ],
  daily_itinerary: [
    {
      day: 1,
      date: "2026-08-01",
      morning: "抵达后前往酒店寄存行李",
      afternoon: "漫步北山街与孤山",
      evening: "湖滨步行街用餐",
      notes: ["午后注意防晒和补水"],
    },
    {
      day: 2,
      date: "2026-08-02",
      morning: "游览灵隐寺",
      afternoon: "探访中国茶叶博物馆",
      evening: "前往杭州东站返程",
      notes: ["灵隐景区建议提前预约"],
    },
  ],
  budget_estimate: [
    { category: "交通", min_amount: 146, max_amount: 220, note: "往返高铁与市内交通" },
    { category: "住宿", min_amount: 500, max_amount: 800, note: "一晚住宿" },
  ],
  practical_reminders: ["车票与景区预约信息以出发前查询为准。"],
};

describe("PlanReportView", () => {
  test("derives human labels, totals, and one verification decision from report data", () => {
    expect(transportLabel("outbound")).toBe("去程");
    expect(transportLabel("return")).toBe("返程");
    expect(totalBudgetRange([{ category: "交通", min_amount: 73, max_amount: 117, note: "高铁" }]))
      .toEqual({ min: 73, max: 117 });
    expect(needsVerification(
      [{ direction: "outbound", train_no: "G1", departure_station: "上海虹桥", arrival_station: "杭州东", departure_time: "08:00", arrival_time: "09:00", duration: "1小时", seat_summary: "充足", price_summary: "73元", reason: "快捷", realtime_verified: false, outside_requested_time_window: false }],
      [],
      [],
    )).toBe(true);
  });

  test("renders decision-first cards without technical field names", () => {
    const wrapper = mount(PlanReportView, { props: { report: completeReport } });
    expect(wrapper.get(".report-hero").text()).toContain("杭州");
    expect(wrapper.findAll("[data-testid^='transport-']")).toHaveLength(2);
    expect(wrapper.get(".daily-timeline").findAll(".timeline-entry")).toHaveLength(2);
    expect(wrapper.get(".budget-summary").text()).toContain("合计");
    expect(wrapper.get("[data-testid='transport-outbound']").text()).toContain("去程");
    expect(wrapper.text()).toContain("上海虹桥");
    expect(wrapper.text()).toContain("Day 1");
    expect(wrapper.text()).toContain("出行前请核验");
    expect(wrapper.text()).not.toContain("departure_station");
    expect(wrapper.text()).not.toContain("realtime_verified");
    expect(wrapper.text()).not.toMatch(/\bdirection:\s/);
    expect(wrapper.findAll("[data-testid='verification-notice']")).toHaveLength(1);
  });

  test("groups ticket candidates into one card per direction without seat details", () => {
    const wrapper = mount(PlanReportView, {
      props: {
        report: {
          ...completeReport,
          transport: [
            { ...completeReport.transport[0], train_no: "G7331", seat_summary: "二等座有票" },
            { ...completeReport.transport[0], train_no: "G7333", seat_summary: "一等座有票" },
            {
              ...completeReport.transport[1],
              seat_summary: "二等座少量",
              outside_requested_time_window: true,
            },
          ],
        },
      },
    });

    expect(wrapper.findAll("[data-testid='transport-outbound']")).toHaveLength(1);
    expect(wrapper.findAll("[data-testid='transport-return']")).toHaveLength(1);
    const outboundText = wrapper.get("[data-testid='transport-outbound']").text();
    expect(outboundText).toContain("去程");
    expect(outboundText).toContain("G7331");
    expect(outboundText).toContain("G7333");
    expect(outboundText).toContain("73 元起");
    expect(wrapper.get("[data-testid='transport-return']").text()).toContain("返程");
    expect(wrapper.text()).not.toContain("二等座有票");
    expect(wrapper.text()).not.toContain("一等座有票");
    expect(wrapper.text()).not.toContain("时段外备选");
  });

  test("uses natural empty states when recommendations or itinerary are absent", () => {
    const wrapper = mount(PlanReportView, {
      props: {
        report: {
          ...completeReport,
          transport: [],
          accommodations: [],
          attractions: [],
          daily_itinerary: [],
          budget_estimate: [],
        },
      },
    });
    expect(wrapper.text()).toContain("暂未获得去程车次");
    expect(wrapper.text()).toContain("暂未获得返程车次");
    expect(wrapper.text()).toContain("暂未获得住宿推荐");
    expect(wrapper.text()).toContain("暂未安排每日行程");
    expect(wrapper.text()).not.toContain("暂无信息");
  });

  test("omits accommodation and attraction location lines when location notes are empty", () => {
    const wrapper = mount(PlanReportView, {
      props: {
        report: {
          ...completeReport,
          accommodations: [{ ...completeReport.accommodations[0], location_note: "" }],
          attractions: [{ ...completeReport.attractions[0], location_note: "" }],
        },
      },
    });

    const accommodation = wrapper.findAll(".decision-grid")[1].get(".decision-card");
    const attraction = wrapper.get(".recommendation-list__item");
    expect(accommodation.findAll("p").filter((paragraph) => paragraph.text() === "")).toHaveLength(0);
    expect(attraction.findAll("p").filter((paragraph) => paragraph.text() === "")).toHaveLength(0);
    expect(attraction.text()).not.toContain("位置提示：");
  });

  test("renders duplicate and empty candidate identifiers without duplicate-key warnings", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);

    try {
      const wrapper = mount(PlanReportView, { props: { report: completeReport } });
      await wrapper.setProps({
        report: {
          ...completeReport,
          transport: [
            { ...completeReport.transport[0], direction: "outbound", train_no: "" },
            { ...completeReport.transport[0], direction: "outbound", train_no: "" },
          ],
          accommodations: [
            { ...completeReport.accommodations[0], name: "" },
            { ...completeReport.accommodations[0], name: "" },
          ],
          attractions: [
            { ...completeReport.attractions[0], name: "" },
            { ...completeReport.attractions[0], name: "" },
          ],
          budget_estimate: [
            { ...completeReport.budget_estimate[0], category: "" },
            { ...completeReport.budget_estimate[0], category: "" },
          ],
        },
      });

      expect(warn.mock.calls.filter(([message]) => String(message).includes("Duplicate keys found"))).toHaveLength(0);
    } finally {
      warn.mockRestore();
    }
  });

  test("renders live 12306 ticket candidates with route times train numbers and fares", () => {
    const wrapper = mount(PlanReportView, {
      props: {
        report: {
          ...completeReport,
          overview: {
            ...completeReport.overview,
            destination: "天津",
          },
          transport: [
            {
              direction: "outbound",
              train_no: "G1252",
              departure_station: "上海虹桥",
              arrival_station: "天津西",
              departure_time: "11:10",
              arrival_time: "16:57",
              duration: "05:47",
              seat_summary: "business: 1；first_class: 3；second_class: 有；no_seat: 有",
              price_summary: "二等座: 764.0元；一等座: 1222.0元；商务座: 2672.0元",
              reason: "12306实时返回车次，出发时间11:10在请求窗口内。",
              realtime_verified: true,
              outside_requested_time_window: false,
            },
            {
              direction: "return",
              train_no: "G657",
              departure_station: "天津南",
              arrival_station: "上海虹桥",
              departure_time: "11:31",
              arrival_time: "16:52",
              duration: "05:21",
              seat_summary: "business: 3；first_class: 8；second_class: 有",
              price_summary: "二等座: 730.0元；一等座: 1169.0元；商务座: 2557.0元",
              reason: "12306实时返回车次，出发时间11:31在请求窗口内。",
              realtime_verified: true,
              outside_requested_time_window: false,
            },
          ],
        },
      },
    });

    const text = wrapper.text();
    expect(text).toContain("G1252");
    expect(text).toContain("上海虹桥");
    expect(text).toContain("天津西");
    expect(text).toContain("二等座: 764.0元");
    expect(text).toContain("G657");
    expect(text).toContain("天津南");
    expect(text).toContain("二等座: 730.0元");
    expect(text).not.toContain("second_class: 有");
    expect(text).not.toContain("12306实时返回车次");
  });
});
