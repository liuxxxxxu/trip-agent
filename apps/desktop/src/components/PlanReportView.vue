<script setup lang="ts">
import { ref, watch } from "vue";
import type { PlanReport } from "../types";
import AccommodationCards from "./report/AccommodationCards.vue";
import BudgetSummary from "./report/BudgetSummary.vue";
import DailyTimeline from "./report/DailyTimeline.vue";
import RecommendationList from "./report/RecommendationList.vue";
import TicketCards from "./report/TicketCards.vue";
import { showsVerificationNotice } from "./report/reportPresentation";
import TripHero from "./report/TripHero.vue";
import VerificationNotice from "./report/VerificationNotice.vue";

const props = defineProps<{ report: PlanReport }>();

type ReportPage = "overview" | "tickets" | "hotels" | "itinerary" | "attractions" | "budget";

const activePage = ref<ReportPage>("overview");
const pages: { id: ReportPage; label: string }[] = [
  { id: "overview", label: "旅行计划" },
  { id: "tickets", label: "车票信息" },
  { id: "hotels", label: "酒店信息" },
  { id: "itinerary", label: "每日行程" },
  { id: "attractions", label: "景点推荐" },
  { id: "budget", label: "预算提醒" },
];

watch(
  () => props.report,
  () => {
    activePage.value = "overview";
  },
);
</script>

<template>
  <section class="report-view" aria-label="旅行计划报告">
    <nav class="report-page-nav" aria-label="报告内容">
      <button
        v-for="page in pages"
        :key="page.id"
        :class="{ active: activePage === page.id }"
        :data-testid="`report-nav-${page.id}`"
        type="button"
        @click="activePage = page.id"
      >
        {{ page.label }}
      </button>
    </nav>

    <section v-if="activePage === 'overview'" data-testid="report-page-overview" class="report-page">
      <TripHero :overview="report.overview" :weather="report.weather" />
      <VerificationNotice
        v-if="showsVerificationNotice(report.transport, report.accommodations, report.attractions, report.practical_reminders)"
        :reminders="report.practical_reminders"
      />
    </section>

    <section v-else-if="activePage === 'tickets'" data-testid="report-page-tickets" class="report-page">
      <TicketCards :transport="report.transport" />
    </section>

    <section v-else-if="activePage === 'hotels'" data-testid="report-page-hotels" class="report-page">
      <AccommodationCards :accommodations="report.accommodations" />
    </section>

    <section v-else-if="activePage === 'itinerary'" data-testid="report-page-itinerary" class="report-page">
      <DailyTimeline :days="report.daily_itinerary" />
    </section>

    <section v-else-if="activePage === 'attractions'" data-testid="report-page-attractions" class="report-page">
      <RecommendationList :attractions="report.attractions" />
    </section>

    <section v-else data-testid="report-page-budget" class="report-page">
      <BudgetSummary :items="report.budget_estimate" />
      <VerificationNotice
        v-if="showsVerificationNotice(report.transport, report.accommodations, report.attractions, report.practical_reminders)"
        :reminders="report.practical_reminders"
      />
    </section>
  </section>
</template>
