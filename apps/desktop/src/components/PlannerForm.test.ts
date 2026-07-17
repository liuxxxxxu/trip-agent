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
});
