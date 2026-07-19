<script setup lang="ts">
defineProps<{ reminders: string[] }>();
</script>

<template>
  <aside data-testid="verification-notice" class="verification-notice">
    <h3>出行前请核验</h3>
    <p>请在出发前集中核验 12306 车票、天气、景区预约和实时路况。</p>
    <ul v-if="reminders.length"><li v-for="reminder in reminders" :key="reminder">{{ reminder }}</li></ul>
  </aside>
</template>
