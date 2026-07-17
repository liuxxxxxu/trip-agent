<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { ClipboardList, History, Settings } from "lucide-vue-next";
import GenerationProgress from "./components/GenerationProgress.vue";
import HistoryView from "./components/HistoryView.vue";
import PlanReportView from "./components/PlanReportView.vue";
import PlannerForm from "./components/PlannerForm.vue";
import SettingsPage from "./components/SettingsPage.vue";
import { exportMarkdown, generatePlan, listHistory, loadConfig, openHistoryReport, saveConfig } from "./api/tauri";
import type { AppConfig, HistoryEntry, PlanReport, PlanRequest } from "./types";

type Tab = "planner" | "history" | "settings";
const configPath = "config.json";
const historyDirectory = "history";
const emptyConfig = (): AppConfig => ({ llm_api_key: "", llm_base_url: "", llm_model_name: "", embedding_api_key: "", embedding_base_url: "", embedding_model_name: "", heweather_api_key: "", baidu_maps_api_key: "" });

const activeTab = ref<Tab>("planner");
const config = ref<AppConfig>(emptyConfig());
const report = ref<PlanReport | null>(null);
const historyEntries = ref<HistoryEntry[]>([]);
const generating = ref(false);
const loadingHistory = ref(false);
const savingConfig = ref(false);
const error = ref("");
const status = computed(() => generating.value ? "正在生成" : report.value ? "计划已生成" : "等待规划");

async function createPlan(request: PlanRequest) {
  generating.value = true;
  error.value = "";
  try { report.value = await generatePlan(request); } catch (reason) { error.value = `生成失败：${String(reason)}`; } finally { generating.value = false; }
}
async function refreshHistory() {
  loadingHistory.value = true;
  error.value = "";
  try { historyEntries.value = await listHistory(historyDirectory); } catch (reason) { error.value = `读取历史记录失败：${String(reason)}`; } finally { loadingHistory.value = false; }
}
async function openHistory(entry: HistoryEntry) {
  error.value = "";
  try { report.value = await openHistoryReport(historyDirectory, entry.id); activeTab.value = "planner"; } catch (reason) { error.value = `打开历史报告失败：${String(reason)}`; }
}
async function exportHistory(entry: HistoryEntry) {
  error.value = "";
  try { await exportMarkdown(`${entry.id}.md`, entry.report); } catch (reason) { error.value = `导出失败：${String(reason)}`; }
}
async function persistConfig(nextConfig: AppConfig) {
  savingConfig.value = true;
  error.value = "";
  try { await saveConfig(configPath, nextConfig); config.value = nextConfig; } catch (reason) { error.value = `保存设置失败：${String(reason)}`; } finally { savingConfig.value = false; }
}
onMounted(async () => {
  try { config.value = await loadConfig(configPath); } catch (reason) { error.value = `加载设置失败：${String(reason)}`; }
});
</script>

<template>
  <main class="app-shell">
    <header class="app-header"><div><p class="app-kicker">TRAVEL PLANNER AGENT</p><h1>旅行计划</h1></div><span class="status-indicator">{{ status }}</span></header>
    <nav class="app-tabs" aria-label="主导航" role="tablist"><button id="planner-tab" :aria-selected="activeTab === 'planner'" :class="{ active: activeTab === 'planner' }" aria-controls="planner-panel" role="tab" type="button" @click="activeTab = 'planner'"><ClipboardList :size="17" />规划</button><button id="history-tab" :aria-selected="activeTab === 'history'" :class="{ active: activeTab === 'history' }" aria-controls="history-panel" role="tab" type="button" @click="activeTab = 'history'; refreshHistory()"><History :size="17" />历史</button><button id="settings-tab" :aria-selected="activeTab === 'settings'" :class="{ active: activeTab === 'settings' }" aria-controls="settings-panel" role="tab" type="button" @click="activeTab = 'settings'"><Settings :size="17" />设置</button></nav>
    <p v-if="error" class="app-error" role="alert">{{ error }}</p>
    <section v-if="activeTab === 'planner'" id="planner-panel" aria-labelledby="planner-tab" class="planner-workspace" role="tabpanel"><aside class="workflow-column"><PlannerForm :disabled="generating" @submit-plan="createPlan" /></aside><section class="report-panel"><GenerationProgress v-if="generating" /><PlanReportView v-else-if="report" :report="report" /><div v-else class="report-placeholder"><ClipboardList :size="24" /><p>填写左侧信息后生成旅行计划。</p></div></section></section>
    <HistoryView v-else-if="activeTab === 'history'" id="history-panel" aria-labelledby="history-tab" role="tabpanel" :entries="historyEntries" :loading="loadingHistory" @refresh="refreshHistory" @open="openHistory" @export="exportHistory" />
    <SettingsPage v-else id="settings-panel" aria-labelledby="settings-tab" role="tabpanel" :config="config" :saving="savingConfig" @save="persistConfig" />
  </main>
</template>
