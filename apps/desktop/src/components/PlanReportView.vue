<script setup lang="ts">
import type { PlanReport } from "../types";
import BudgetSummary from "./report/BudgetSummary.vue";
import DailyTimeline from "./report/DailyTimeline.vue";
import DecisionCards from "./report/DecisionCards.vue";
import RecommendationList from "./report/RecommendationList.vue";
import { needsVerification } from "./report/reportPresentation";
import TripHero from "./report/TripHero.vue";
import VerificationNotice from "./report/VerificationNotice.vue";

defineProps<{ report: PlanReport }>();
</script>

<template>
  <section class="report-view" aria-label="旅行计划报告">
    <TripHero :overview="report.overview" :weather="report.weather" />
    <DecisionCards :transport="report.transport" :accommodations="report.accommodations" />
    <DailyTimeline :days="report.daily_itinerary" />
    <RecommendationList :attractions="report.attractions" />
    <BudgetSummary :items="report.budget_estimate" />
    <VerificationNotice
      v-if="needsVerification(report.transport, report.accommodations, report.attractions)"
      :reminders="report.practical_reminders"
    />
  </section>
</template>
