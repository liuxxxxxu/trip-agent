<script setup lang="ts">
import type { Overview, WeatherSection } from "../../types";

defineProps<{ overview: Overview; weather: WeatherSection }>();
</script>

<template>
  <header class="report-hero" data-testid="trip-hero">
    <div class="report-hero__heading">
      <p class="card-kicker">旅行计划</p>
      <h2>{{ overview.destination }} · {{ overview.trip_days }} 天</h2>
    </div>
    <div class="report-hero__meta" aria-label="行程摘要">
      <span>{{ overview.date_range }}</span>
      <span>预算 {{ overview.budget_range }}</span>
      <span>{{ weather.mode === "real_forecast" ? "实时天气" : "天气提示" }}</span>
    </div>
    <p class="report-hero__fit">{{ overview.preference_fit }}</p>
    <section class="report-hero__weather" aria-label="天气摘要">
      <h3>{{ weather.mode === "real_forecast" ? "实时天气" : "天气提示" }}</h3>
      <p>{{ weather.summary }}</p>
      <ul v-if="weather.packing_notes.length">
        <li v-for="note in weather.packing_notes" :key="note">{{ note }}</li>
      </ul>
    </section>
  </header>
</template>
