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
              <strong>{{ item.departure_station }} → {{ item.arrival_station }}</strong>
              <span>{{ item.train_no }}</span>
            </div>
            <dl class="ticket-meta">
              <div><dt>时间</dt><dd>{{ item.departure_time }} → {{ item.arrival_time }}</dd></div>
              <div><dt>耗时</dt><dd>{{ item.duration }}</dd></div>
              <div><dt>票价</dt><dd>{{ item.price_summary }}</dd></div>
            </dl>
          </li>
        </ol>
        <p v-else>暂未获得{{ transportLabel(direction) }}车次</p>
      </article>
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
