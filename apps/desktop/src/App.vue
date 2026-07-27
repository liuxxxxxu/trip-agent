<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { ClipboardList, History, Settings } from "lucide-vue-next";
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
const historyEntries = ref<HistoryEntry[]>([]);
const generating = ref(false);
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

async function createPlan(request: PlanRequest) {
  generating.value = true;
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
    report.value = await openHistoryReport(entry.id);
    activeTab.value = "planner";
  } catch (reason) {
    error.value = `打开历史报告失败：${String(reason)}`;
  }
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
      role="tabpanel"
    >
      <aside class="workflow-column">
        <PlannerForm :disabled="generating" @submit-plan="createPlan" />
      </aside>
      <section class="report-panel">
        <GenerationProgress v-if="generating" :message="progress?.message" />
        <PlanReportView v-else-if="report" :report="report" />
        <div v-else class="report-placeholder">
          <ClipboardList :size="24" />
          <p>填写左侧信息后生成旅行计划。</p>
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
