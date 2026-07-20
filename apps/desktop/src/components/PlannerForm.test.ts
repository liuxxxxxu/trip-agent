import { mount } from "@vue/test-utils";
import { describe, expect, test } from "vitest";
import PlannerForm, { invalidTimeRangeMessage, requiredFieldsMessage, submitPlanRequest } from "./PlannerForm.vue";

describe("PlannerForm", () => {
  test("renders the required-fields validation message for an empty submission", async () => {
    const wrapper = mount(PlannerForm);

    await wrapper.find("form").trigger("submit");

    expect(wrapper.get('[role="alert"]').text()).toBe(requiredFieldsMessage);
    expect(wrapper.emitted("submit-plan")).toBeUndefined();
  });

  test("renders date inputs with an ISO-friendly picker hint", () => {
    const wrapper = mount(PlannerForm);

    const dateInputs = wrapper.findAll('input[type="date"]');

    expect(dateInputs).toHaveLength(2);
    expect(dateInputs.every((input) => input.attributes("lang") === "en-CA")).toBe(true);
    expect(wrapper.text()).toContain("YYYY-MM-DD");
  });

  test("renders four required time inputs for the outbound and return ranges", () => {
    const wrapper = mount(PlannerForm);

    const timeInputs = wrapper.findAll('input[type="time"]');

    expect(timeInputs).toHaveLength(4);
    expect(timeInputs.every((input) => input.attributes("required") !== undefined)).toBe(true);
  });

  test("does not emit when a required time boundary is missing", async () => {
    const wrapper = mount(PlannerForm);
    const cityInputs = wrapper.findAll('input[autocomplete="address-level2"]');
    const dateInputs = wrapper.findAll('input[type="date"]');
    const timeInputs = wrapper.findAll('input[type="time"]');

    await cityInputs[0].setValue("上海");
    await cityInputs[1].setValue("杭州");
    await dateInputs[0].setValue("2026-08-01");
    await dateInputs[1].setValue("2026-08-03");
    await timeInputs[1].setValue("12:00");
    await timeInputs[2].setValue("09:00");
    await timeInputs[3].setValue("17:00");
    await wrapper.find("form").trigger("submit");

    expect(wrapper.get('[role="alert"]')).toBeTruthy();
    expect(wrapper.emitted("submit-plan")).toBeUndefined();
  });

  test("does not emit when a departure range is reversed", async () => {
    const wrapper = mount(PlannerForm);
    const cityInputs = wrapper.findAll('input[autocomplete="address-level2"]');
    const dateInputs = wrapper.findAll('input[type="date"]');
    const timeInputs = wrapper.findAll('input[type="time"]');

    await cityInputs[0].setValue("上海");
    await cityInputs[1].setValue("杭州");
    await dateInputs[0].setValue("2026-08-01");
    await dateInputs[1].setValue("2026-08-03");
    await timeInputs[0].setValue("12:00");
    await timeInputs[1].setValue("08:00");
    await timeInputs[2].setValue("09:00");
    await timeInputs[3].setValue("17:00");
    await wrapper.find("form").trigger("submit");

    expect(wrapper.get('[role="alert"]')).toBeTruthy();
    expect(wrapper.emitted("submit-plan")).toBeUndefined();
  });

  test("does not submit malformed nonempty time values", () => {
    const emittedRequests: unknown[] = [];

    const message = submitPlanRequest({
      departure_city: "上海",
      destination_city: "杭州",
      departure_date: "2026-08-01",
      return_date: "2026-08-03",
      outbound_departure_time_start: "abc",
      outbound_departure_time_end: "def",
      return_departure_time_start: "09:00",
      return_departure_time_end: "17:00",
      budget_min: 0,
      budget_max: 0,
      preference_tags: [],
      freeform_requirements: "",
    }, (request) => emittedRequests.push(request));

    expect(message).toBe(invalidTimeRangeMessage);
    expect(emittedRequests).toHaveLength(0);
  });

  test("emits all time range values with a valid plan request", async () => {
    const wrapper = mount(PlannerForm);
    const cityInputs = wrapper.findAll('input[autocomplete="address-level2"]');
    const dateInputs = wrapper.findAll('input[type="date"]');
    const timeInputs = wrapper.findAll('input[type="time"]');

    await cityInputs[0].setValue("上海");
    await cityInputs[1].setValue("杭州");
    await dateInputs[0].setValue("2026-08-01");
    await dateInputs[1].setValue("2026-08-03");
    await timeInputs[0].setValue("08:00");
    await timeInputs[1].setValue("12:00");
    await timeInputs[2].setValue("09:00");
    await timeInputs[3].setValue("17:00");
    await wrapper.find("form").trigger("submit");

    expect(wrapper.emitted("submit-plan")).toEqual([[expect.objectContaining({
      outbound_departure_time_start: "08:00",
      outbound_departure_time_end: "12:00",
      return_departure_time_start: "09:00",
      return_departure_time_end: "17:00",
    })]]);
  });
});
