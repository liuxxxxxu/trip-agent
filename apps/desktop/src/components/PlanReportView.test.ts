import { mount } from "@vue/test-utils";
import { describe, expect, test } from "vitest";
import type { PlanReport } from "../types";
import PlanReportView from "./PlanReportView.vue";
import { needsVerification, showsVerificationNotice, totalBudgetRange, transportLabel } from "./report/reportPresentation";

const completeReport: PlanReport = {
  overview: {
    destination: "\u676d\u5dde",
    date_range: "2026-08-01 \u81f3 2026-08-02",
    trip_days: 2,
    budget_range: "1500\u20132500 \u5143",
    preference_fit: "\u517c\u987e\u4eba\u6587\u6f2b\u6e38\u4e0e\u6c5f\u5357\u98ce\u666f",
  },
  transport: [
    {
      direction: "outbound",
      train_no: "G7501",
      departure_station: "\u4e0a\u6d77\u8679\u6865",
      arrival_station: "\u676d\u5dde\u4e1c",
      departure_time: "08:00",
      arrival_time: "08:45",
      duration: "45 \u5206\u949f",
      seat_summary: "\u4e8c\u7b49\u5ea7\u53ef\u552e",
      price_summary: "73 \u5143\u8d77",
      reason: "\u65e9\u95f4\u62b5\u8fbe",
      realtime_verified: false,
      outside_requested_time_window: false,
    },
    {
      direction: "return",
      train_no: "G7350",
      departure_station: "\u676d\u5dde\u4e1c",
      arrival_station: "\u4e0a\u6d77\u8679\u6865",
      departure_time: "19:00",
      arrival_time: "19:48",
      duration: "48 \u5206\u949f",
      seat_summary: "\u4e8c\u7b49\u5ea7\u53ef\u552e",
      price_summary: "73 \u5143\u8d77",
      reason: "\u8fd4\u7a0b\u65f6\u95f4\u4ece\u5bb9",
      realtime_verified: true,
      outside_requested_time_window: false,
    },
  ],
  weather: {
    mode: "seasonal_guidance",
    summary: "\u76db\u590f\u708e\u70ed\u4e14\u53ef\u80fd\u6709\u9635\u96e8\u3002",
    packing_notes: ["\u643a\u5e26\u906e\u9633\u5e3d"],
  },
  accommodations: [
    {
      name: "\u6e56\u6ee8\u6b65\u884c\u533a\u9152\u5e97",
      reason: "\u9760\u8fd1\u897f\u6e56\u4e0e\u5730\u94c1\uff0c\u9002\u5408\u8f7b\u677e\u65c5\u884c",
      location_note: "\u6e56\u6ee8\u5546\u5708",
      realtime_verified: true,
      hotel_id: "12345",
      price_summary: "\u7ea6 680 \u5143/\u665a\uff0c\u542b\u7a0e\u8d39",
      room_summary: "\u9ad8\u7ea7\u5927\u5e8a\u623f\uff0c\u53ef\u552e",
      cancellation_note: "\u5165\u4f4f\u524d\u4e00\u65e5\u53ef\u514d\u8d39\u53d6\u6d88",
    },
  ],
  attractions: [
    {
      name: "\u897f\u6e56\u73af\u6e56\u6f2b\u6b65",
      reason: "\u9002\u5408\u4ece\u5bb9\u6e38\u89c8",
      location_note: "\u65ad\u6865",
      realtime_verified: true,
      image_url: "",
      image_source: "",
      image_credit: "",
      image_license: "",
      image_page_url: "",
    },
  ],
  daily_itinerary: [
    { day: 1, date: "2026-08-01", morning: "\u62b5\u8fbe", afternoon: "\u6f2b\u6b65", evening: "\u7528\u9910", notes: [] },
  ],
  budget_estimate: [{ category: "\u4ea4\u901a", min_amount: 146, max_amount: 220, note: "\u5f80\u8fd4\u9ad8\u94c1" }],
  practical_reminders: ["\u51fa\u53d1\u524d\u67e5\u8be2"],
};

describe("PlanReportView", () => {
  test("renders overview page by default", () => {
    const wrapper = mount(PlanReportView, { props: { report: completeReport } });

    expect(wrapper.get('[data-testid="report-page-overview"]').isVisible()).toBe(true);
    expect(wrapper.text()).toContain("\u676d\u5dde");
    expect(wrapper.text()).toContain("G7501");
  });

  test("renders the overview as a main report area with a supporting rail", () => {
    const wrapper = mount(PlanReportView, { props: { report: completeReport } });

    expect(wrapper.get('[data-testid="report-main-column"]').isVisible()).toBe(true);
    expect(wrapper.get('[data-testid="trip-hero"]').text()).toContain("\u76db\u590f\u708e\u70ed");
    expect(wrapper.get('[data-testid="report-support-rail"]').isVisible()).toBe(true);
    expect(wrapper.get('[data-testid="report-weather-card"]').text()).toContain("\u76db\u590f\u708e\u70ed");
    expect(wrapper.get('[data-testid="report-budget-card"]').text()).toContain("146\u2013220 \u5143");
    expect(wrapper.get('[data-testid="report-support-rail"]').text()).toContain("\u51fa\u884c\u524d\u8bf7\u6838\u9a8c");
  });

  test("keeps the pre-trip reminder card when all recommendations are verified", () => {
    const verifiedReport: PlanReport = {
      ...completeReport,
      transport: completeReport.transport.map((item) => ({ ...item, realtime_verified: true })),
      accommodations: completeReport.accommodations.map((item) => ({ ...item, realtime_verified: true })),
      attractions: completeReport.attractions.map((item) => ({ ...item, realtime_verified: true })),
      practical_reminders: [
        "\u96e8\u5929\u51fa\u884c\u8bf7\u643a\u5e26\u96e8\u5177\uff0c\u6ce8\u610f\u9632\u6ed1",
        "\u63d0\u524d\u9884\u8ba2\u9152\u5e97\u5e76\u786e\u8ba4\u53d6\u6d88\u653f\u7b56",
        "\u51fa\u53d1\u524d\u518d\u6b21\u786e\u8ba4\u5929\u6c14\u9884\u8b66",
      ],
    };

    const wrapper = mount(PlanReportView, { props: { report: verifiedReport } });

    expect(wrapper.get('[data-testid="verification-notice"]').isVisible()).toBe(true);
    expect(wrapper.text()).toContain("\u51fa\u884c\u524d\u8bf7\u6838\u9a8c");
    expect(wrapper.text()).toContain("\u96e8\u5929\u51fa\u884c\u8bf7\u643a\u5e26\u96e8\u5177");
    expect(wrapper.text()).toContain("\u63d0\u524d\u9884\u8ba2\u9152\u5e97\u5e76\u786e\u8ba4\u53d6\u6d88\u653f\u7b56");
  });

  test("switches to ticket page", async () => {
    const wrapper = mount(PlanReportView, { props: { report: completeReport } });

    await wrapper.get('[data-testid="report-nav-tickets"]').trigger("click");

    expect(wrapper.get('[data-testid="report-page-tickets"]').isVisible()).toBe(true);
    expect(wrapper.text()).toContain("\u4e0a\u6d77\u8679\u6865 -> \u676d\u5dde\u4e1c");
  });

  test("ticket page does not render provider-shaped raw seat inventory", async () => {
    const report: PlanReport = {
      ...completeReport,
      transport: [
        {
          ...completeReport.transport[0],
          seat_summary: "second_class: \u6709",
        },
      ],
    };
    const wrapper = mount(PlanReportView, { props: { report } });

    await wrapper.get('[data-testid="report-nav-tickets"]').trigger("click");

    expect(wrapper.get('[data-testid="report-page-tickets"]').isVisible()).toBe(true);
    expect(wrapper.text()).not.toContain("second_class: \u6709");
  });

  test("ticket page shows four outbound and four return options with concise fields", async () => {
    const manyTickets = Array.from({ length: 5 }, (_, index) => [
      {
        ...completeReport.transport[0],
        direction: "outbound" as const,
        train_no: `G10${index}`,
        departure_station: `出发站${index}`,
        arrival_station: `到达站${index}`,
        departure_time: `08:0${index}`,
        arrival_time: `09:0${index}`,
        duration: `${index + 1} 小时`,
        outside_requested_time_window: index === 0,
        seat_summary: `余票字段${index}`,
        price_summary: `${100 + index} 元`,
        reason: `去程推荐理由${index}`,
      },
      {
        ...completeReport.transport[1],
        direction: "return" as const,
        train_no: `G20${index}`,
        departure_station: `返程出发站${index}`,
        arrival_station: `返程到达站${index}`,
        departure_time: `18:0${index}`,
        arrival_time: `19:0${index}`,
        duration: `${index + 2} 小时`,
        seat_summary: `返程余票字段${index}`,
        price_summary: `${200 + index} 元`,
        reason: `返程推荐理由${index}`,
      },
    ]).flat();
    const wrapper = mount(PlanReportView, {
      props: { report: { ...completeReport, transport: manyTickets } },
    });

    await wrapper.get('[data-testid="report-nav-tickets"]').trigger("click");

    expect(wrapper.findAll('[data-testid="ticket-row-outbound"]').length).toBe(4);
    expect(wrapper.findAll('[data-testid="ticket-row-return"]').length).toBe(4);
    expect(wrapper.text()).toContain("出发站0 -> 到达站0");
    expect(wrapper.text()).toContain("08:00 -> 09:00");
    expect(wrapper.text()).toContain("1 小时");
    expect(wrapper.text()).toContain("100 元");
    expect(wrapper.text()).not.toContain("出发站4 -> 到达站4");
    expect(wrapper.text()).not.toContain("返程出发站4 -> 返程到达站4");
    expect(wrapper.text()).not.toContain("余票字段0");
    expect(wrapper.text()).not.toContain("去程推荐理由0");
    expect(wrapper.text()).toContain("G100 出发站0 -> 到达站0");
    expect(wrapper.text()).not.toContain("时段外备选");
  });

  test("hotel page shows at most six recommendations", async () => {
    const accommodations = Array.from({ length: 7 }, (_, index) => ({
      ...completeReport.accommodations[0],
      name: `酒店${index}`,
      hotel_id: `hotel-${index}`,
    }));
    const wrapper = mount(PlanReportView, {
      props: { report: { ...completeReport, accommodations } },
    });

    await wrapper.get('[data-testid="report-nav-hotels"]').trigger("click");

    expect(wrapper.findAll('[data-testid="hotel-card"]').length).toBe(6);
    expect(wrapper.text()).toContain("酒店0");
    expect(wrapper.text()).toContain("酒店5");
    expect(wrapper.text()).not.toContain("酒店6");
  });

  test("switches to hotel page and renders only hotel recommendation details", async () => {
    const wrapper = mount(PlanReportView, { props: { report: completeReport } });

    await wrapper.get('[data-testid="report-nav-hotels"]').trigger("click");

    expect(wrapper.get('[data-testid="report-page-hotels"]').isVisible()).toBe(true);
    expect(wrapper.text()).toContain("住宿推荐");
    expect(wrapper.text()).toContain("推荐理由");
    expect(wrapper.text()).toContain("靠近西湖与地铁，适合轻松旅行");
    expect(wrapper.text()).not.toContain("\u9ad8\u7ea7\u5927\u5e8a\u623f\uff0c\u53ef\u552e");
    expect(wrapper.text()).not.toContain("\u7ea6 680 \u5143/\u665a\uff0c\u542b\u7a0e\u8d39");
    expect(wrapper.text()).not.toContain("\u5165\u4f4f\u524d\u4e00\u65e5\u53ef\u514d\u8d39\u53d6\u6d88");
  });

  test("hides unverified concrete-looking accommodations and shows an empty hotel state", async () => {
    const unverifiedName = "Fabricated Hotel";
    const wrapper = mount(PlanReportView, {
      props: {
        report: {
          ...completeReport,
          accommodations: [
            {
              ...completeReport.accommodations[0],
              name: unverifiedName,
              location_note: "Station area",
              reason: "Choose a verified hotel nearby",
              realtime_verified: false,
              hotel_id: "generic-hotel",
              price_summary: "CNY 500",
              room_summary: "Generic room",
              cancellation_note: "Generic cancellation",
            },
          ],
        },
      },
    });

    await wrapper.get('[data-testid="report-nav-hotels"]').trigger("click");

    expect(wrapper.findAll('[data-testid="hotel-card"]').length).toBe(0);
    expect(wrapper.get('[data-testid="hotel-empty-state"]').isVisible()).toBe(true);
    expect(wrapper.text()).not.toContain(unverifiedName);
    expect(wrapper.text()).not.toContain("Station area");
    expect(wrapper.text()).not.toContain("Generic room");
    expect(wrapper.text()).not.toContain("CNY 500");
    expect(wrapper.text()).not.toContain("Generic cancellation");
  });

  test("hides verified accommodations without a location", async () => {
    const wrapper = mount(PlanReportView, {
      props: {
        report: {
          ...completeReport,
          accommodations: [
            {
              ...completeReport.accommodations[0],
              location_note: "",
            },
          ],
        },
      },
    });

    await wrapper.get('[data-testid="report-nav-hotels"]').trigger("click");

    expect(wrapper.findAll('[data-testid="hotel-card"]').length).toBe(0);
    expect(wrapper.get('[data-testid="hotel-empty-state"]').isVisible()).toBe(true);
  });

  test("renders each report page from the report navigation", async () => {
    const wrapper = mount(PlanReportView, { props: { report: completeReport } });

    for (const page of ["itinerary", "attractions", "budget"] as const) {
      await wrapper.get(`[data-testid="report-nav-${page}"]`).trigger("click");
      expect(wrapper.get(`[data-testid="report-page-${page}"]`).isVisible()).toBe(true);
    }
  });

  test("resets to overview when the report changes", async () => {
    const wrapper = mount(PlanReportView, { props: { report: completeReport } });
    await wrapper.get('[data-testid="report-nav-tickets"]').trigger("click");
    await wrapper.setProps({ report: { ...completeReport, overview: { ...completeReport.overview, destination: "\u5929\u6d25" } } });

    expect(wrapper.get('[data-testid="report-page-overview"]').isVisible()).toBe(true);
    expect(wrapper.text()).toContain("\u5929\u6d25");
  });

  test("derives report presentation helpers from report data", () => {
    expect(transportLabel("outbound")).toBe("\u53bb\u7a0b");
    expect(transportLabel("return")).toBe("\u8fd4\u7a0b");
    expect(totalBudgetRange(completeReport.budget_estimate)).toEqual({ min: 146, max: 220 });
    expect(needsVerification(completeReport.transport, completeReport.accommodations, completeReport.attractions)).toBe(true);
    expect(
      showsVerificationNotice(
        completeReport.transport.map((item) => ({ ...item, realtime_verified: true })),
        completeReport.accommodations,
        completeReport.attractions,
        completeReport.practical_reminders,
      ),
    ).toBe(true);
  });

  test("attractions page renders optional wikimedia image attribution", async () => {
    const report: PlanReport = Object.assign({}, completeReport, {
      attractions: [
        Object.assign({}, completeReport.attractions[0], {
          name: "West Lake",
          image_url: "https://upload.wikimedia.org/thumb/west-lake.jpg",
          image_source: "Wikimedia Commons",
          image_credit: "Example Author",
          image_license: "CC BY-SA 4.0",
          image_page_url: "https://commons.wikimedia.org/wiki/File:West_Lake.jpg",
        }),
        Object.assign({}, completeReport.attractions[0], {
          name: "Lingyin Temple",
          image_url: "",
          image_source: "",
          image_credit: "",
          image_license: "",
          image_page_url: "",
        }),
      ],
    });
    const wrapper = mount(PlanReportView, { props: { report } });

    await wrapper.get('[data-testid="report-nav-attractions"]').trigger("click");

    const images = wrapper.findAll('[data-testid="attraction-image"]');
    expect(images.length).toBe(1);
    expect(images[0].attributes("src")).toBe("https://upload.wikimedia.org/thumb/west-lake.jpg");
    expect(images[0].attributes("alt")).toBe("West Lake");
    expect(wrapper.get('[data-testid="attraction-attribution"]').text()).toContain("Wikimedia Commons");
    expect(wrapper.get('[data-testid="attraction-attribution"]').text()).toContain("Example Author");
    expect(wrapper.get('[data-testid="attraction-attribution"]').text()).toContain("CC BY-SA 4.0");
    expect(wrapper.get('[data-testid="attraction-attribution-link"]').attributes("href")).toBe(
      "https://commons.wikimedia.org/wiki/File:West_Lake.jpg",
    );
  });

  test("attractions page renders a matching placeholder when image fields are omitted", async () => {
    const report = {
      ...completeReport,
      attractions: [
        {
          name: "Baidu Attraction",
          reason: "A valid recommendation without Wikimedia metadata",
          location_note: "West Lake",
          realtime_verified: true,
        },
      ],
    } as PlanReport;
    const wrapper = mount(PlanReportView, { props: { report } });

    await wrapper.get('[data-testid="report-nav-attractions"]').trigger("click");

    expect(wrapper.text()).toContain("Baidu Attraction");
    expect(wrapper.find('[data-testid="attraction-image"]').exists()).toBe(false);
    expect(wrapper.get('[data-testid="attraction-image-placeholder"]').text()).toContain("Baidu Attraction");
    expect(wrapper.find('[data-testid="attraction-attribution"]').exists()).toBe(false);
  });

  test("attractions page hides an image that fails to load but keeps attribution", async () => {
    const report: PlanReport = {
      ...completeReport,
      attractions: [
        {
          ...completeReport.attractions[0],
          name: "West Lake",
          image_url: "https://upload.wikimedia.org/broken.jpg",
          image_source: "Wikimedia Commons",
          image_credit: "Example Author",
          image_license: "CC BY-SA 4.0",
          image_page_url: "https://commons.wikimedia.org/wiki/File:West_Lake.jpg",
        },
      ],
    };
    const wrapper = mount(PlanReportView, { props: { report } });

    await wrapper.get('[data-testid="report-nav-attractions"]').trigger("click");
    await wrapper.get('[data-testid="attraction-image"]').trigger("error");

    expect(wrapper.find('[data-testid="attraction-image"]').exists()).toBe(false);
    expect(wrapper.get('[data-testid="attraction-attribution"]').text()).toContain("Example Author");
  });
});
