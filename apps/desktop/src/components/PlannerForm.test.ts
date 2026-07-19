import { mount } from "@vue/test-utils";
import { describe, expect, test } from "vitest";
import PlannerForm, { requiredFieldsMessage } from "./PlannerForm.vue";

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
});
