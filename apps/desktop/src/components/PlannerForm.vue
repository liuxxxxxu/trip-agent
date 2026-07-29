<script lang="ts">
import type { PlanRequest } from "../types";

export const requiredFieldsMessage = "请填写出发城市、目的地和日期";

export const invalidTimeRangeMessage = "请填写去程和返程的出发时段，且开始时间必须早于结束时间。";
const strictTimePattern = /^(?:[01]\d|2[0-3]):[0-5]\d$/;

export function hasValidTimeRanges(request: PlanRequest): boolean {
  return Boolean(
    request.outbound_departure_time_start
    && request.outbound_departure_time_end
    && request.return_departure_time_start
    && request.return_departure_time_end
    && strictTimePattern.test(request.outbound_departure_time_start)
    && strictTimePattern.test(request.outbound_departure_time_end)
    && strictTimePattern.test(request.return_departure_time_start)
    && strictTimePattern.test(request.return_departure_time_end)
    && request.outbound_departure_time_start < request.outbound_departure_time_end
    && request.return_departure_time_start < request.return_departure_time_end,
  );
}

export function submitPlanRequest(request: PlanRequest, emit: (request: PlanRequest) => void): string {
  if (!request.departure_city.trim() || !request.destination_city.trim() || !request.departure_date || !request.return_date) {
    return requiredFieldsMessage;
  }
  if (!hasValidTimeRanges(request)) {
    return invalidTimeRangeMessage;
  }
  emit(request);
  return "";
}
</script>

<script setup lang="ts">
import { reactive, ref, watch } from "vue";
import { Send } from "lucide-vue-next";

const emit = defineEmits<{ "submit-plan": [request: PlanRequest] }>();
const props = defineProps<{ disabled?: boolean; initialRequest?: PlanRequest }>();

const preferenceOptions = ["美食", "自然", "人文", "亲子", "轻松", "摄影"];
const validationMessage = ref("");
const form = reactive<PlanRequest>({
  departure_city: "",
  destination_city: "",
  departure_date: "",
  return_date: "",
  outbound_departure_time_start: "",
  outbound_departure_time_end: "",
  return_departure_time_start: "",
  return_departure_time_end: "",
  budget_min: 0,
  budget_max: 0,
  preference_tags: [],
  freeform_requirements: "",
});

function applyInitialRequest(request: PlanRequest | undefined) {
  if (!request) return;
  Object.assign(form, {
    ...request,
    preference_tags: [...request.preference_tags],
  });
}

watch(() => props.initialRequest, applyInitialRequest, { immediate: true });

function submitPlan() {
  validationMessage.value = submitPlanRequest(
    { ...form, preference_tags: [...form.preference_tags] },
    (request) => emit("submit-plan", request),
  );
}
</script>

<template>
  <form class="planner-form" @submit.prevent="submitPlan">
    <div class="form-heading"><h2>新建行程</h2><span>填写旅行偏好</span></div>
    <p v-if="validationMessage" class="form-message" role="alert">{{ validationMessage }}</p>
    <label>出发城市<input v-model.trim="form.departure_city" autocomplete="address-level2" placeholder="例如：上海" /></label>
    <label>目的地<input v-model.trim="form.destination_city" autocomplete="address-level2" placeholder="例如：杭州" /></label>
    <div class="form-grid">
      <div>
        <label>
          出发日期
          <span class="field-hint">YYYY-MM-DD</span>
          <input v-model="form.departure_date" lang="en-CA" inputmode="numeric" type="date" />
        </label>
        <span>
          <label>最早出发<input v-model="form.outbound_departure_time_start" type="time" required /></label>
          <label>最晚出发<input v-model="form.outbound_departure_time_end" type="time" required /></label>
        </span>
      </div>
      <div>
        <label>
          返程日期
          <span class="field-hint">YYYY-MM-DD</span>
          <input v-model="form.return_date" lang="en-CA" inputmode="numeric" type="date" />
        </label>
        <span>
          <label>最早出发<input v-model="form.return_departure_time_start" type="time" required /></label>
          <label>最晚出发<input v-model="form.return_departure_time_end" type="time" required /></label>
        </span>
      </div>
    </div>
    <div class="form-grid">
      <label>预算下限<input v-model.number="form.budget_min" type="number" min="0" placeholder="0" /></label>
      <label>预算上限<input v-model.number="form.budget_max" type="number" min="0" placeholder="0" /></label>
    </div>
    <fieldset><legend>偏好标签</legend><div class="tag-list"><label v-for="tag in preferenceOptions" :key="tag" class="tag-option"><input v-model="form.preference_tags" type="checkbox" :value="tag" />{{ tag }}</label></div></fieldset>
    <label>补充需求<textarea v-model.trim="form.freeform_requirements" rows="4" placeholder="例如：尽量少换乘，适合带老人出行" /></label>
    <button class="primary-button" type="submit" :disabled="disabled"><Send :size="16" />{{ disabled ? "正在生成" : "生成计划" }}</button>
  </form>
</template>
