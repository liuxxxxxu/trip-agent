<script lang="ts">
import type { PlanReport } from "../types";

export const reportSections: Array<{ key: keyof PlanReport; title: string }> = [
  { key: "overview", title: "行程概览" }, { key: "transport", title: "往返交通" },
  { key: "weather", title: "天气与行李" }, { key: "accommodations", title: "住宿建议" },
  { key: "attractions", title: "景点建议" }, { key: "daily_itinerary", title: "每日安排" },
  { key: "budget_estimate", title: "预算估算" }, { key: "practical_reminders", title: "实用提醒" },
];
</script>

<script setup lang="ts">
defineProps<{ report: import("../types").PlanReport }>();

function entries(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [value];
}

function formatValue(value: unknown): string {
  if (value === null || value === undefined) return "暂无信息";
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") return String(value);
  if (typeof value === "object") {
    return Object.entries(value as Record<string, unknown>).map(([key, item]) => `${key}: ${formatValue(item)}`).join(" · ");
  }
  return "暂无信息";
}

function isUnverified(value: unknown): boolean {
  return Boolean(value && typeof value === "object" && (value as Record<string, unknown>).realtime_verified === false);
}
</script>

<template>
  <section class="report-view" aria-label="旅行计划报告">
    <header class="report-header"><div><h2>旅行计划</h2><p>生成结果</p></div></header>
    <section v-for="section in reportSections" :key="section.key" class="report-section">
      <h3>{{ section.title }}</h3>
      <div class="report-rows">
        <div v-for="(item, index) in entries(report[section.key])" :key="index" class="report-row">
          <span class="report-value">{{ formatValue(item) }}</span><small v-if="isUnverified(item)">未实时验证</small>
        </div>
      </div>
    </section>
  </section>
</template>
