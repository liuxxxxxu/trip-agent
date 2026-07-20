<script setup lang="ts">
import { computed } from "vue";
import type { BudgetItem } from "../../types";
import { totalBudgetRange } from "./reportPresentation";

const props = defineProps<{ items: BudgetItem[] }>();
const total = computed(() => totalBudgetRange(props.items));
</script>

<template>
  <section class="budget-summary" aria-labelledby="budget-title">
    <h2 id="budget-title">预算估算</h2>
    <ul v-if="items.length">
      <li v-for="(item, index) in items" :key="`budget-${item.category || 'uncategorized'}-${index}`">
        <strong>{{ item.category }}</strong>
        <span>{{ item.min_amount }}–{{ item.max_amount }} 元</span>
        <p>{{ item.note }}</p>
      </li>
    </ul>
    <p v-else>暂未获得预算估算</p>
    <p v-if="total"><strong>合计：</strong>{{ total.min }}–{{ total.max }} 元</p>
  </section>
</template>
