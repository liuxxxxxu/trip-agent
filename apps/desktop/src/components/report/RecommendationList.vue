<script setup lang="ts">
import { ref } from "vue";

import type { Recommendation } from "../../types";

defineProps<{ attractions: Recommendation[] }>();

const failedImageUrls = ref(new Set<string>());

function hideFailedImage(imageUrl: string): void {
  failedImageUrls.value = new Set([...failedImageUrls.value, imageUrl]);
}

function attributionParts(item: Recommendation): string[] {
  return [item.image_source, item.image_credit, item.image_license].filter((part): part is string => Boolean(part?.trim()));
}
</script>

<template>
  <section class="recommendation-list" aria-labelledby="attractions-title">
    <h2 id="attractions-title">景点推荐</h2>
    <article v-for="(item, index) in attractions" :key="`attraction-${item.name || 'unnamed'}-${index}`" class="recommendation-list__item">
      <img
        v-if="item.image_url && !failedImageUrls.has(item.image_url)"
        data-testid="attraction-image"
        class="recommendation-list__image"
        :src="item.image_url"
        :alt="item.name"
        loading="lazy"
        @error="hideFailedImage(item.image_url)"
      />
      <div v-else data-testid="attraction-image-placeholder" class="recommendation-list__image-placeholder" aria-hidden="true">
        <span>{{ item.name }}</span>
        <small v-if="item.location_note">{{ item.location_note }}</small>
      </div>
      <div class="recommendation-list__content">
        <h3>{{ item.name }}</h3>
        <p>{{ item.reason }}</p>
        <p v-if="item.location_note">位置提示：{{ item.location_note }}</p>
        <p v-if="attributionParts(item).length > 0" data-testid="attraction-attribution" class="recommendation-list__attribution">
          <a v-if="item.image_page_url" data-testid="attraction-attribution-link" :href="item.image_page_url" target="_blank" rel="noreferrer">
            {{ attributionParts(item).join(" · ") }}
          </a>
          <span v-else>{{ attributionParts(item).join(" · ") }}</span>
        </p>
      </div>
    </article>
    <p v-if="attractions.length === 0">暂未获得景点推荐</p>
  </section>
</template>
