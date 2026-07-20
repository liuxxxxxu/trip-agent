<script setup lang="ts">
import type { DayPlan } from "../../types";

defineProps<{ days: DayPlan[] }>();
</script>

<template>
  <section class="daily-timeline" aria-labelledby="daily-itinerary-title">
    <h2 id="daily-itinerary-title">每日行程</h2>
    <article v-for="day in days" :key="`${day.day}-${day.date}`" class="timeline-entry">
      <h3>Day {{ day.day }} · {{ day.date }}</h3>
      <dl>
        <div><dt>上午</dt><dd>{{ day.morning }}</dd></div>
        <div><dt>下午</dt><dd>{{ day.afternoon }}</dd></div>
        <div><dt>晚上</dt><dd>{{ day.evening }}</dd></div>
      </dl>
      <template v-if="day.notes.length">
        <h4>今日贴士</h4>
        <ul><li v-for="note in day.notes" :key="note">{{ note }}</li></ul>
      </template>
    </article>
    <p v-if="days.length === 0">暂未安排每日行程</p>
  </section>
</template>
