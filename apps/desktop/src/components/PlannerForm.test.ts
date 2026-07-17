import { describe, expect, test } from "vitest";
import { requiredFieldsMessage, submitPlanRequest } from "./PlannerForm.vue";

describe("PlannerForm", () => {
  test("does not emit an empty plan and shows the required fields message", async () => {
    const emitted: unknown[] = [];
    const message = submitPlanRequest({ departure_city: "", destination_city: "", departure_date: "", return_date: "", budget_min: 0, budget_max: 0, preference_tags: [], freeform_requirements: "" }, (request) => emitted.push(request));
    expect(emitted).toEqual([]);
    expect(message).toBe(requiredFieldsMessage);
  });
});
