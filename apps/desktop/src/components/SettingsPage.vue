<script setup lang="ts">
import { reactive, watch } from "vue";
import { Save } from "lucide-vue-next";
import type { AppConfig } from "../types";

const props = defineProps<{ config: AppConfig; saving?: boolean }>();
const emit = defineEmits<{ save: [config: AppConfig] }>();
const form = reactive<AppConfig>({ ...props.config });
watch(() => props.config, (config) => Object.assign(form, config), { deep: true });
</script>

<template>
  <form class="settings-page" @submit.prevent="emit('save', { ...form })">
    <div class="page-heading"><h2>设置</h2><p>密钥仅保存在本机配置文件中。</p></div>
    <section><h3>模型服务</h3><label>API 密钥<input v-model="form.llm_api_key" type="password" autocomplete="new-password" /></label><label>服务地址<input v-model.trim="form.llm_base_url" type="url" /></label><label>模型名称<input v-model.trim="form.llm_model_name" /></label></section>
    <section><h3>Embedding</h3><label>API 密钥<input v-model="form.embedding_api_key" type="password" autocomplete="new-password" /></label><label>服务地址<input v-model.trim="form.embedding_base_url" type="url" /></label><label>模型名称<input v-model.trim="form.embedding_model_name" /></label></section>
    <section><h3>出行服务</h3><label>和风天气 API 密钥<input v-model="form.heweather_api_key" type="password" autocomplete="new-password" /></label><label>百度地图 API 密钥<input v-model="form.baidu_maps_api_key" type="password" autocomplete="new-password" /></label></section>
    <button class="primary-button" type="submit" :disabled="saving"><Save :size="16" />{{ saving ? "正在保存" : "保存设置" }}</button>
  </form>
</template>
