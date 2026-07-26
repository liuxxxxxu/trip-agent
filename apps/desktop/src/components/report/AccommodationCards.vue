<script setup lang="ts">
import { computed } from "vue";
import type { AccommodationOption } from "../../types";

const props = defineProps<{ accommodations: AccommodationOption[] }>();
const genericAccommodationMarkers = [
  "附近连锁酒店",
  "周边酒店",
  "商圈酒店",
  "住宿策略",
  "住宿建议",
  "未命名住宿",
  "可核验酒店",
  "station area chain hotel",
  "accommodation guidance",
  "hotel guidance",
];

function isGenericAccommodationName(name: string): boolean {
  const normalized = name.replace(/\s+/g, "").toLowerCase();
  return !normalized || genericAccommodationMarkers.some(
    (marker) => normalized.includes(marker.replace(/\s+/g, "").toLowerCase()),
  );
}

const visibleAccommodations = computed(() =>
  props.accommodations
    .filter(
      (item) =>
        item.realtime_verified &&
        Boolean(item.location_note.trim()) &&
        !isGenericAccommodationName(item.name),
    )
    .slice(0, 6),
);
</script>

<template>
  <section aria-label="酒店信息">
    <h2>酒店信息</h2>
    <div class="decision-grid">
      <article
        v-for="(item, index) in visibleAccommodations"
        :key="`accommodation-${item.hotel_id || item.name || 'unnamed'}-${index}`"
        class="decision-card"
        data-testid="hotel-card"
      >
        <p class="card-kicker">住宿推荐</p>
        <h3>{{ item.name }}</h3>
        <p v-if="item.location_note">{{ item.location_note }}</p>
        <p class="card-reason"><strong>推荐理由：</strong>{{ item.reason }}</p>
      </article>
      <p v-if="visibleAccommodations.length === 0" data-testid="hotel-empty-state">
        暂未获得可核验酒店
      </p>
    </div>
  </section>
</template>
