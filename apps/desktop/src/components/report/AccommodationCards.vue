<script setup lang="ts">
import { computed } from "vue";
import type { AccommodationOption } from "../../types";

const props = defineProps<{ accommodations: AccommodationOption[] }>();
const visibleAccommodations = computed(() => props.accommodations.slice(0, 6));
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
        <dl
          v-if="item.location_note || item.price_summary || item.room_summary || item.cancellation_note || item.reason"
          class="hotel-meta"
        >
          <div v-if="item.location_note"><dt>位置</dt><dd>{{ item.location_note }}</dd></div>
          <div v-if="item.price_summary"><dt>价格</dt><dd>{{ item.price_summary }}</dd></div>
          <div v-if="item.room_summary"><dt>房型</dt><dd>{{ item.room_summary }}</dd></div>
          <div v-if="item.cancellation_note"><dt>退改</dt><dd>{{ item.cancellation_note }}</dd></div>
          <div v-if="item.reason"><dt>推荐理由</dt><dd>{{ item.reason }}</dd></div>
        </dl>
      </article>
      <p v-if="accommodations.length === 0" class="decision-card">暂未获得住宿推荐</p>
    </div>
  </section>
</template>
