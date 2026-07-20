<script setup lang="ts">
import type { Recommendation } from "../../types";

defineProps<{ attractions: Recommendation[] }>();
</script>

<template>
  <section class="recommendation-list" aria-labelledby="attractions-title">
    <h2 id="attractions-title">景点推荐</h2>
    <article v-for="(item, index) in attractions" :key="`attraction-${item.name || 'unnamed'}-${index}`" class="recommendation-list__item">
      <h3>{{ item.name }}</h3>
      <p>{{ item.reason }}</p>
      <p v-if="item.location_note">位置提示：{{ item.location_note }}</p>
    </article>
    <p v-if="attractions.length === 0">暂未获得景点推荐</p>
  </section>
</template>
