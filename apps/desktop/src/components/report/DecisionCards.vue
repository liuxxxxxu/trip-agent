<script setup lang="ts">
import type { Recommendation, TransportOption } from "../../types";
import { transportLabel } from "./reportPresentation";

defineProps<{ transport: TransportOption[]; accommodations: Recommendation[] }>();
</script>

<template>
  <section aria-label="交通与住宿决策">
    <h2>往返交通</h2>
    <div class="decision-grid">
      <article v-for="(item, index) in transport" :key="`transport-${item.direction || 'unknown'}-${item.train_no || 'unknown'}-${index}`" :data-testid="`transport-${item.direction}`" class="decision-card">
        <p class="card-kicker">{{ transportLabel(item.direction) }}</p>
        <h3>{{ item.departure_station }} → {{ item.arrival_station }}</h3>
        <p>{{ item.departure_time }} 出发 · {{ item.arrival_time }} 抵达</p>
        <dl>
          <div><dt>耗时</dt><dd>{{ item.duration }}</dd></div>
          <div><dt>参考票价</dt><dd>{{ item.price_summary }}</dd></div>
        </dl>
        <p v-if="item.train_no">参考车次：{{ item.train_no }}</p>
        <p class="card-reason">{{ item.reason }}</p>
      </article>
      <p v-if="transport.length === 0" class="decision-card">暂未获得可用车次，建议在 12306 查询</p>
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
