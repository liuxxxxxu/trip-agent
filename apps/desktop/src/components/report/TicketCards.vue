<script setup lang="ts">
import { computed } from "vue";
import type { TransportOption } from "../../types";
import { transportLabel } from "./reportPresentation";

const props = defineProps<{ transport: TransportOption[] }>();

const outboundTransport = computed(() => props.transport.filter((item) => item.direction === "outbound").slice(0, 3));
const returnTransport = computed(() => props.transport.filter((item) => item.direction === "return").slice(0, 3));

function displaySeatSummary(summary: string): string {
  return /(?:^|[\s,;])[_a-z]+(?:_[a-z]+)+\s*:/.test(summary) ? "" : summary;
}
</script>

<template>
  <section aria-label="车票信息">
    <h2>往返交通</h2>
    <div class="decision-grid">
      <article
        v-for="([direction, items]) in [['outbound', outboundTransport], ['return', returnTransport]] as const"
        :key="direction"
        :data-testid="`transport-${direction}`"
        class="decision-card"
      >
        <p class="card-kicker">{{ transportLabel(direction) }}</p>
        <h3>{{ transportLabel(direction) }}车票候选</h3>
        <ol v-if="items.length" class="ticket-list">
          <li v-for="(item, index) in items" :key="`transport-${direction}-${item.train_no || 'unknown'}-${index}`" class="ticket-row">
            <div class="ticket-route">
              <strong>{{ item.departure_station }} -&gt; {{ item.arrival_station }}</strong>
              <span>{{ item.train_no }}</span>
            </div>
            <p v-if="item.outside_requested_time_window" class="card-kicker">时段外备选</p>
            <dl class="ticket-meta">
              <div><dt>时间</dt><dd>{{ item.departure_time }} -&gt; {{ item.arrival_time }}</dd></div>
              <div><dt>耗时</dt><dd>{{ item.duration }}</dd></div>
              <div v-if="displaySeatSummary(item.seat_summary)"><dt>余票</dt><dd>{{ displaySeatSummary(item.seat_summary) }}</dd></div>
              <div><dt>票价</dt><dd>{{ item.price_summary }}</dd></div>
            </dl>
          </li>
        </ol>
        <p v-else>暂未获得{{ transportLabel(direction) }}车次</p>
      </article>
    </div>
  </section>
</template>
