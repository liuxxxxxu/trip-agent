<script setup lang="ts">
import type { Overview, WeatherSection } from "../../types";

defineProps<{ overview: Overview; weather: WeatherSection }>();
</script>

<template>
  <header class="report-hero">
    <p>旅行计划</p>
    <h2>{{ overview.destination }} · {{ overview.trip_days }} 天</h2>
    <p>{{ overview.date_range }} · 预算 {{ overview.budget_range }}</p>
    <p>{{ overview.preference_fit }}</p>
    <section aria-label="天气与行李">
      <h3>天气与行李</h3>
      <p>{{ weather.summary }}</p>
      <ul v-if="weather.packing_notes.length">
        <li v-for="note in weather.packing_notes" :key="note">{{ note }}</li>
      </ul>
    </section>
  </header>
</template>
