import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import type { AppConfig, HistoryEntry, PlanReport, PlanRequest, ProgressUpdate } from "../types";

export const generatePlan = (request: PlanRequest) =>
  invoke<PlanReport>("generate_plan", { request });

export const saveConfig = (config: AppConfig) =>
  invoke<AppConfig>("save_config", { config });

export const loadConfig = () => invoke<AppConfig>("load_config");

export const listHistory = () => invoke<HistoryEntry[]>("list_history");

export const openHistoryReport = (id: string) =>
  invoke<PlanReport>("open_history_report", { id });

export const deleteHistory = (id: string) =>
  invoke<void>("delete_history", { id });

export const saveHistory = (report: PlanReport, request: PlanRequest) =>
  invoke<HistoryEntry>("save_history", { report, request });

export const exportMarkdown = (id: string, report: PlanReport) =>
  invoke<void>("export_markdown", { id, report });

export const onPlanProgress = (handler: (progress: ProgressUpdate) => void) =>
  listen<ProgressUpdate>("plan-progress", (event) => handler(event.payload));
