<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { ClipboardList, History, Pencil, Settings, Sparkles } from "lucide-vue-next";
import GenerationProgress from "./components/GenerationProgress.vue";
import HistoryView from "./components/HistoryView.vue";
import PlanReportView from "./components/PlanReportView.vue";
import PlannerForm from "./components/PlannerForm.vue";
import SettingsPage from "./components/SettingsPage.vue";
import pipiBackground from "../../../ref_info/Pipi.jpg";
import {
  deleteHistory,
  exportMarkdown,
  generatePlan,
  listHistory,
  loadConfig,
  onPlanProgress,
  openHistoryReport,
  saveConfig,
  saveHistory,
} from "./api/tauri";
import type { AppConfig, HistoryEntry, PlanReport, PlanRequest, ProgressUpdate } from "./types";

type Tab = "planner" | "history" | "settings";

const emptyConfig = (): AppConfig => ({
  llm_api_key: "",
  llm_base_url: "",
  llm_model_name: "",
  embedding_api_key: "",
  embedding_base_url: "",
  embedding_model_name: "",
  heweather_api_key: "",
  baidu_maps_api_key: "",
});

const activeTab = ref<Tab>("planner");
const config = ref<AppConfig>(emptyConfig());
const report = ref<PlanReport | null>(null);
const lastRequest = ref<PlanRequest | null>(null);
const historyEntries = ref<HistoryEntry[]>([]);
const generating = ref(false);
const editingRequest = ref(false);
const loadingHistory = ref(false);
const savingConfig = ref(false);
const deletingHistoryId = ref<string | null>(null);
const error = ref("");
const progress = ref<ProgressUpdate | null>(null);
const shellStyle = computed(() => ({
  "--app-bg-image": `url("${pipiBackground}")`,
}));
let stopProgressListener: (() => void) | undefined;

const status = computed(() =>
  generating.value ? "正在生成" : report.value ? "计划已生成" : "等待规划",
);

const showInputCanvas = computed(() => activeTab.value === "planner" && !generating.value && (!report.value || editingRequest.value));
const showCriteriaSummary = computed(() => activeTab.value === "planner" && Boolean(report.value || lastRequest.value));
const criteriaSummary = computed(() => {
  if (lastRequest.value) {
    const request = lastRequest.value;
    const budget =
      request.budget_min || request.budget_max
        ? `${request.budget_min || 0}–${request.budget_max || 0} 元`
        : "预算待定";

    return {
      route: `${request.departure_city} → ${request.destination_city}`,
      dates: `${request.departure_date} 至 ${request.return_date}`,
      budget,
      preferences: request.preference_tags.length ? request.preference_tags.join("、") : "偏好待补充",
    };
  }

  if (report.value) {
    return {
      route: report.value.overview.destination,
      dates: report.value.overview.date_range,
      budget: report.value.overview.budget_range,
      preferences: report.value.overview.preference_fit,
    };
  }

  return null;
});

const workspacePreview = computed(() => ({
  route: criteriaSummary.value?.route ?? "出发地 → 目的地",
  dates: criteriaSummary.value?.dates ?? "日期待填写",
  budget: criteriaSummary.value?.budget ?? "预算待填写",
  preferences: criteriaSummary.value?.preferences ?? "偏好待补充",
}));

function resetPlanner() {
  report.value = null;
  lastRequest.value = null;
  editingRequest.value = false;
  progress.value = null;
  generating.value = false;
  activeTab.value = "planner";
}

async function createPlan(request: PlanRequest) {
  generating.value = true;
  editingRequest.value = false;
  lastRequest.value = request;
  progress.value = {
    stage: "startup",
    message: "正在启动旅行规划服务...",
  };
  error.value = "";
  try {
    const generated = await generatePlan(request);
    report.value = generated;
    generating.value = false;
    void persistGeneratedReport(generated, request);
  } catch (reason) {
    error.value = `generate plan failed: ${String(reason)}`;
    generating.value = false;
  }
}

async function persistGeneratedReport(generated: PlanReport, request: PlanRequest) {
  try {
    const saved = await saveHistory(generated, request);
    historyEntries.value = [saved, ...historyEntries.value.filter((entry) => entry.id !== saved.id)];
  } catch (reason) {
    error.value = `save history failed: ${String(reason)}`;
  }
}

async function refreshHistory() {
  loadingHistory.value = true;
  error.value = "";
  try {
    historyEntries.value = await listHistory();
  } catch (reason) {
    error.value = `读取历史记录失败：${String(reason)}`;
  } finally {
    loadingHistory.value = false;
  }
}

async function openHistory(entry: HistoryEntry) {
  error.value = "";
  try {
    report.value = entry.report ?? (await openHistoryReport(entry.id));
    lastRequest.value = entry.request ?? null;
    editingRequest.value = false;
    activeTab.value = "planner";
  } catch (reason) {
    error.value = `打开历史报告失败：${String(reason)}`;
  }
}

function openRequestEditor() {
  editingRequest.value = true;
}

async function exportHistory(entry: HistoryEntry) {
  error.value = "";
  try {
    await exportMarkdown(entry.id, entry.report);
  } catch (reason) {
    error.value = `导出失败：${String(reason)}`;
  }
}

async function removeHistory(entry: HistoryEntry) {
  if (deletingHistoryId.value || !window.confirm("Delete this history entry?")) {
    return;
  }

  deletingHistoryId.value = entry.id;
  error.value = "";
  try {
    await deleteHistory(entry.id);
    historyEntries.value = historyEntries.value.filter((item) => item.id !== entry.id);
  } catch (reason) {
    error.value = `delete history failed: ${String(reason)}`;
  } finally {
    deletingHistoryId.value = null;
  }
}

async function persistConfig(nextConfig: AppConfig) {
  savingConfig.value = true;
  error.value = "";
  try {
    config.value = await saveConfig(nextConfig);
  } catch (reason) {
    error.value = `保存设置失败：${String(reason)}`;
  } finally {
    savingConfig.value = false;
  }
}

onMounted(async () => {
  try {
    stopProgressListener = await onPlanProgress((update) => {
      progress.value = update;
    });
  } catch (reason) {
    error.value = `订阅生成进度失败：${String(reason)}`;
  }
  try {
    config.value = await loadConfig();
  } catch (reason) {
    error.value = `加载设置失败：${String(reason)}`;
  }
});

onUnmounted(() => stopProgressListener?.());
</script>

<template>
  <main class="app-shell" :style="shellStyle">
    <header class="app-header">
      <div>
        <p class="app-kicker">TRAVEL PLANNER AGENT</p>
        <h1>旅行计划</h1>
      </div>
      <span class="status-indicator">{{ status }}</span>
    </header>

    <nav class="app-tabs" aria-label="主导航" role="tablist">
      <button
        id="planner-tab"
        :aria-selected="activeTab === 'planner'"
        :class="{ active: activeTab === 'planner' }"
        aria-controls="planner-panel"
        role="tab"
        type="button"
        @click="activeTab = 'planner'"
      >
        <ClipboardList :size="17" />规划
      </button>
      <button
        id="history-tab"
        :aria-selected="activeTab === 'history'"
        :class="{ active: activeTab === 'history' }"
        aria-controls="history-panel"
        role="tab"
        type="button"
        @click="activeTab = 'history'; refreshHistory()"
      >
        <History :size="17" />历史
      </button>
      <button
        id="settings-tab"
        :aria-selected="activeTab === 'settings'"
        :class="{ active: activeTab === 'settings' }"
        aria-controls="settings-panel"
        role="tab"
        type="button"
        @click="activeTab = 'settings'"
      >
        <Settings :size="17" />设置
      </button>
    </nav>

    <p v-if="error" class="app-error" role="alert">{{ error }}</p>

    <section
      v-if="activeTab === 'planner'"
      id="planner-panel"
      aria-labelledby="planner-tab"
      class="planner-workspace"
      :class="{
        'planner-workspace--entry': !report && !generating,
        'planner-workspace--progress': generating,
        'planner-workspace--report': report && !generating,
        'planner-workspace--editing': editingRequest,
      }"
      role="tabpanel"
    >
      <header v-if="showCriteriaSummary && criteriaSummary" class="plan-criteria-summary" data-testid="plan-criteria-summary">
        <div>
          <p class="app-kicker">CURRENT TRIP</p>
          <h2>{{ criteriaSummary.route }}</h2>
        </div>
        <div class="criteria-pills" aria-label="当前规划条件">
          <span>{{ criteriaSummary.dates }}</span>
          <span>{{ criteriaSummary.budget }}</span>
          <span>{{ criteriaSummary.preferences }}</span>
        </div>
        <div class="summary-actions">
          <button
            v-if="lastRequest"
            class="secondary-button"
            data-testid="edit-plan-request"
            type="button"
            @click="openRequestEditor"
          >
            <Pencil :size="15" />修改条件
          </button>
          <button
            class="secondary-button"
            data-testid="new-plan-request"
            type="button"
            @click="resetPlanner"
          >
            <ClipboardList :size="15" />新建行程
          </button>
        </div>
      </header>

      <section v-if="showInputCanvas" class="planner-input-canvas" data-testid="planner-input-canvas">
        <PlannerForm :disabled="generating" :initial-request="lastRequest ?? undefined" @submit-plan="createPlan" />
        <aside v-if="!report" class="planner-preview-rail" data-testid="planner-empty-state">
          <section class="planner-preview-hero">
            <div class="planner-preview-hero__heading">
              <p class="card-kicker">工作台预览</p>
              <Sparkles :size="18" />
            </div>
            <h2>准备生成旅行方案</h2>
            <p>提交后会在这里整理交通、住宿、每日行程、预算估算和出行前提醒。</p>
            <div class="planner-preview-meta">
              <span>{{ workspacePreview.route }}</span>
              <span>{{ workspacePreview.dates }}</span>
              <span>{{ workspacePreview.budget }}</span>
            </div>
          </section>

          <section class="planner-preview-card">
            <p class="card-kicker">输出结构</p>
            <div class="planner-preview-list">
              <div>
                <strong>交通</strong>
                <span>筛选候选车次与换乘方案</span>
              </div>
              <div>
                <strong>酒店</strong>
                <span>比对位置、评分和预算区间</span>
              </div>
              <div>
                <strong>行程</strong>
                <span>按天排好节奏和停留时间</span>
              </div>
            </div>
          </section>

          <section class="planner-preview-card planner-preview-card--accent">
            <p class="card-kicker">当前偏好</p>
            <p class="planner-preview-text">{{ workspacePreview.preferences }}</p>
          </section>
        </aside>
      </section>

      <section class="report-panel" :class="{ 'report-panel--with-editor': showInputCanvas && report }">
        <GenerationProgress v-if="generating" :message="progress?.message" />
        <PlanReportView v-else-if="report" :report="report" data-testid="planner-report-canvas" />
        <div v-else-if="!showInputCanvas" class="report-placeholder">
          <ClipboardList :size="24" />
          <p>填写旅行需求后生成计划。</p>
        </div>
      </section>
    </section>

    <HistoryView
      v-else-if="activeTab === 'history'"
      id="history-panel"
      aria-labelledby="history-tab"
      role="tabpanel"
      :entries="historyEntries"
      :loading="loadingHistory"
      :deleting-id="deletingHistoryId"
      @refresh="refreshHistory"
      @open="openHistory"
      @export="exportHistory"
      @delete="removeHistory"
    />

    <SettingsPage
      v-else
      id="settings-panel"
      aria-labelledby="settings-tab"
      role="tabpanel"
      :config="config"
      :saving="savingConfig"
      @save="persistConfig"
    />
  </main>
</template>
