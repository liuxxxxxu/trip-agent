<script setup lang="ts">
import { Download, FolderOpen, RefreshCw, Trash2 } from "lucide-vue-next";
import type { HistoryEntry } from "../types";

defineProps<{ entries: HistoryEntry[]; loading?: boolean; deletingId?: string | null }>();
defineEmits<{ refresh: []; open: [entry: HistoryEntry]; export: [entry: HistoryEntry]; delete: [entry: HistoryEntry] }>();
</script>

<template>
  <section class="history-view">
    <header class="page-heading">
      <div>
        <h2>历史记录</h2>
        <p>本机保存的旅行计划。</p>
      </div>
      <button class="icon-button" type="button" title="刷新历史记录" @click="$emit('refresh')">
        <RefreshCw :size="17" />
      </button>
    </header>
    <p v-if="loading" class="muted">正在加载历史记录...</p>
    <p v-else-if="!entries.length" class="empty-state">暂无历史记录。</p>
    <ul v-else class="history-list">
      <li v-for="entry in entries" :key="entry.id">
        <div>
          <strong>{{ entry.title }}</strong>
          <span>{{ entry.created_at }}</span>
        </div>
        <div class="history-actions">
          <button class="icon-button" type="button" title="打开报告" data-testid="open-history" @click="$emit('open', entry)">
            <FolderOpen :size="17" />
          </button>
          <button class="icon-button" type="button" title="导出 Markdown" @click="$emit('export', entry)">
            <Download :size="17" />
          </button>
          <button
            class="icon-button danger-button"
            type="button"
            :aria-busy="deletingId === entry.id"
            :disabled="deletingId === entry.id"
            :title="deletingId === entry.id ? '正在删除历史记录' : '删除历史记录'"
            data-testid="delete-history"
            @click="$emit('delete', entry)"
          >
            <Trash2 :size="17" />
          </button>
        </div>
      </li>
    </ul>
  </section>
</template>
