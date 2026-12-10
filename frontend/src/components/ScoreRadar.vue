<script setup lang="ts">
import { computed } from "vue";

export interface RadarDim {
  dimension: string;
  score: number;
}

const props = withDefaults(
  defineProps<{
    dims: RadarDim[];
    emptyHint?: string;
  }>(),
  {
    emptyHint: "维度不足 3 项，暂不绘制雷达图",
  },
);

const W = 240;
const H = 220;
const CX = 120;
const CY = 108;
const RADIUS = 64;
const LEVELS = [0.25, 0.5, 0.75, 1];

function angleOf(i: number, n: number): number {
  return ((-90 + (i * 360) / n) * Math.PI) / 180;
}

const verts = computed(() =>
  props.dims.map((d, i) => {
    const ang = angleOf(i, props.dims.length);
    const r = (Math.max(0, Math.min(100, d.score)) / 100) * RADIUS;
    return [CX + r * Math.cos(ang), CY + r * Math.sin(ang)] as const;
  }),
);

const poly = computed(() => verts.value.map((p) => p.join(",")).join(" "));

const grids = computed(() =>
  LEVELS.map((k) =>
    props.dims
      .map((_, i) => {
        const ang = angleOf(i, props.dims.length);
        return `${CX + RADIUS * k * Math.cos(ang)},${CY + RADIUS * k * Math.sin(ang)}`;
      })
      .join(" "),
  ),
);

const axes = computed(() =>
  props.dims.map((_, i) => {
    const ang = angleOf(i, props.dims.length);
    return { x: CX + RADIUS * Math.cos(ang), y: CY + RADIUS * Math.sin(ang) };
  }),
);

const labels = computed(() =>
  props.dims.map((d, i) => {
    const ang = angleOf(i, props.dims.length);
    const cos = Math.cos(ang);
    const x = CX + (RADIUS + 16) * cos;
    const y = CY + (RADIUS + 16) * Math.sin(ang);
    let anchor = "middle";
    if (cos > 0.3) anchor = "start";
    else if (cos < -0.3) anchor = "end";
    return { x, y: y + 3, anchor, text: `${d.dimension} ${Math.round(d.score)}` };
  }),
);
</script>

<template>
  <svg v-if="dims.length >= 3" :viewBox="`0 0 ${W} ${H}`" class="radar-svg">
    <polygon
      v-for="(g, i) in grids"
      :key="'g' + i"
      :points="g"
      fill="none"
      stroke="var(--border)"
      stroke-width="0.9"
    />
    <line
      v-for="(a, i) in axes"
      :key="'a' + i"
      :x1="CX"
      :y1="CY"
      :x2="a.x"
      :y2="a.y"
      stroke="var(--border)"
      stroke-width="0.9"
    />
    <polygon
      :points="poly"
      fill="var(--primary)"
      fill-opacity="0.2"
      stroke="var(--primary)"
      stroke-width="2"
      stroke-linejoin="round"
    />
    <circle v-for="(p, i) in verts" :key="'p' + i" :cx="p[0]" :cy="p[1]" r="3.2" fill="var(--primary)" />
    <text
      v-for="(l, i) in labels"
      :key="'l' + i"
      :x="l.x"
      :y="l.y"
      :text-anchor="l.anchor"
      dominant-baseline="central"
      font-size="10"
      fill="var(--text-2)"
    >
      {{ l.text }}
    </text>
  </svg>
  <div v-else class="radar-empty">{{ emptyHint }}</div>
</template>

<style scoped>
.radar-svg {
  width: 100%;
  max-width: 280px;
  display: block;
  margin: 0 auto;
}
.radar-empty {
  text-align: center;
  padding: 24px 8px;
  font-size: 13px;
  color: var(--text-2);
}
</style>
