import { invoke } from "@tauri-apps/api/core";
import type { AppConfig, HistoryEntry, PlanReport, PlanRequest } from "../types";

export const generatePlan = (request: PlanRequest) =>
  invoke<PlanReport>("generate_plan", { request });

export const loadConfigTemplate = () => invoke<AppConfig>("load_config_template");

export const saveConfig = (path: string, config: AppConfig) =>
  invoke<void>("save_config", { path, config });

export const loadConfig = (path: string) => invoke<AppConfig>("load_config", { path });

export const listHistory = (directory: string) =>
  invoke<HistoryEntry[]>("list_history", { directory });

export const openHistoryReport = (directory: string, id: string) =>
  invoke<PlanReport>("open_history_report", { directory, id });

export const exportMarkdown = (path: string, report: PlanReport) =>
  invoke<void>("export_markdown", { path, report });
