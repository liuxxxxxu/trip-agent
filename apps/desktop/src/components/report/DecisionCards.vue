<script setup lang="ts">
import { computed } from "vue";
import type { Recommendation, TransportOption } from "../../types";
import { transportLabel } from "./reportPresentation";

const props = defineProps<{ transport: TransportOption[]; accommodations: Recommendation[] }>();

const outboundTransport = computed(() => props.transport.filter((item) => item.direction === "outbound").slice(0, 3));
const returnTransport = computed(() => props.transport.filter((item) => item.direction === "return").slice(0, 3));
</script>

<template>
  <section aria-label="交通与住宿决策">
    <h2>往返交通</h2>
    <div v-for="([direction, items]) in [['outbound', outboundTransport], ['return', returnTransport]] as const" :key="direction">
      <h3>{{ transportLabel(direction) }}车次</h3>
      <div class="decision-grid">
        <article v-for="(item, index) in items" :key="`transport-${direction}-${item.train_no || 'unknown'}-${index}`" :data-testid="`transport-${direction}`" class="decision-card">
          <p class="card-kicker">{{ transportLabel(direction) }}</p>
          <h3>{{ item.departure_station }} → {{ item.arrival_station }}</h3>
          <p>{{ item.departure_time }} 出发 · {{ item.arrival_time }} 抵达</p>
          <dl>
            <div><dt>耗时</dt><dd>{{ item.duration }}</dd></div>
            <div><dt>座席</dt><dd>{{ item.seat_summary }}</dd></div>
            <div><dt>参考票价</dt><dd>{{ item.price_summary }}</dd></div>
          </dl>
          <p v-if="item.train_no">参考车次：{{ item.train_no }}</p>
          <p v-if="item.outside_requested_time_window">时段外备选</p>
          <p class="card-reason">{{ item.reason }}</p>
        </article>
        <p v-if="items.length === 0" class="decision-card">暂未获得{{ transportLabel(direction) }}车次</p>
      </div>
    </div>

    <h2>住宿建议</h2>
    <div class="decision-grid">
      <article v-for="(item, index) in accommodations" :key="`accommodation-${item.name || 'unnamed'}-${index}`" class="decision-card">
        <p class="card-kicker">住宿推荐</p>
        <h3>{{ item.name }}</h3>
        <p v-if="item.location_note">{{ item.location_note }}</p>
        <p class="card-reason">{{ item.reason }}</p>
      </article>
      <p v-if="accommodations.length === 0" class="decision-card">暂未获得住宿推荐</p>
    </div>
  </section>
</template>
