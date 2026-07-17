<script setup lang="ts">
import { LoaderCircle } from "lucide-vue-next";
</script>

<template>
  <section class="generation-progress" aria-live="polite"><LoaderCircle :size="20" class="spin" /><div><strong>正在生成旅行计划</strong><p>正在整理路线、预算和出行提醒。</p></div></section>
</template>
