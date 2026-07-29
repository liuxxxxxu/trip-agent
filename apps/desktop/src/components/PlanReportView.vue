<script setup lang="ts">
import { computed, ref, watch } from "vue";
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

const showVerificationNotice = computed(() =>
  showsVerificationNotice(
    props.report.transport,
    props.report.accommodations,
    props.report.attractions,
    props.report.practical_reminders,
  ),
);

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

    <section
      v-if="activePage === 'overview'"
      data-testid="report-page-overview"
      class="report-page report-page--advisor"
    >
      <div class="report-main-column" data-testid="report-main-column">
        <TripHero :overview="report.overview" :weather="report.weather" />
        <TicketCards :transport="report.transport" />
        <AccommodationCards :accommodations="report.accommodations" />
        <DailyTimeline :days="report.daily_itinerary" />
      </div>

      <aside class="report-support-rail" data-testid="report-support-rail" aria-label="辅助信息">
        <section class="rail-card weather-card" data-testid="report-weather-card" aria-label="天气与行李">
          <p class="card-kicker">天气与行李</p>
          <h3>{{ report.weather.mode === "real_forecast" ? "实时天气" : "天气提示" }}</h3>
          <p>{{ report.weather.summary }}</p>
          <ul v-if="report.weather.packing_notes.length">
            <li v-for="note in report.weather.packing_notes" :key="note">{{ note }}</li>
          </ul>
        </section>

        <section class="rail-card" data-testid="report-budget-card" aria-label="预算概览">
          <BudgetSummary :items="report.budget_estimate" />
        </section>

        <VerificationNotice
          v-if="showVerificationNotice"
          :reminders="report.practical_reminders"
        />
      </aside>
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
      <VerificationNotice v-if="showVerificationNotice" :reminders="report.practical_reminders" />
    </section>
  </section>
</template>
