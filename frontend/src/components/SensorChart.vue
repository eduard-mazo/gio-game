<script setup lang="ts">
import { computed, ref } from 'vue'

/**
 * Serie temporal de un unico sensor.
 *
 * Cada sensor tiene su propia tarjeta y su propia escala: presion y
 * temperatura NO comparten grafica (dos magnitudes distintas en un mismo
 * eje serian ilegibles). Al ser una sola serie, el titulo la identifica y
 * no hace falta leyenda.
 */
interface Props {
  title: string
  unit: string
  /** Valor actual. `null` mientras no ha llegado telemetria. */
  value?: number | null
  data?: number[]
  min?: number
  max?: number
  /** Umbral de alarma, dibujado como linea discontinua. `null` lo oculta. */
  threshold?: number | null
  color?: string
  alarm?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  value: null,
  data: () => [],
  min: 0,
  max: 100,
  threshold: null,
  color: '#3987e5',
  alarm: false,
})

/** Un punto de la serie ya proyectado al sistema de coordenadas del SVG. */
interface PlotPoint {
  /** Valor en unidades de ingenieria. */
  v: number
  /** Indice dentro de la serie. */
  i: number
  x: number
  y: number
}

const W = 320
const H = 96
const PAD = { t: 10, r: 10, b: 10, l: 10 }

const hoverIndex = ref<number | null>(null)

const points = computed<PlotPoint[]>(() => {
  const d = props.data
  if (!d.length) return []
  const span = Math.max(1, d.length - 1)
  const range = props.max - props.min || 1
  const innerW = W - PAD.l - PAD.r
  const innerH = H - PAD.t - PAD.b

  return d.map((v, i) => ({
    v,
    i,
    x: PAD.l + (i / span) * innerW,
    y: PAD.t + innerH - ((v - props.min) / range) * innerH,
  }))
})

const linePath = computed(() =>
  points.value.map((p, i) => `${i === 0 ? 'M' : 'L'}${p.x.toFixed(2)},${p.y.toFixed(2)}`).join(' '),
)

const areaPath = computed(() => {
  const p = points.value
  // El area necesita los dos extremos para cerrarse contra la base.
  const first = p[0]
  const last = p[p.length - 1]
  if (!first || !last || p.length < 2) return ''
  const base = H - PAD.b
  return `${linePath.value} L${last.x.toFixed(2)},${base} L${first.x.toFixed(2)},${base} Z`
})

const thresholdY = computed<number | null>(() => {
  if (props.threshold == null) return null
  const range = props.max - props.min || 1
  const innerH = H - PAD.t - PAD.b
  return PAD.t + innerH - ((props.threshold - props.min) / range) * innerH
})

const last = computed<PlotPoint | null>(() => points.value[points.value.length - 1] ?? null)
const active = computed<PlotPoint | null>(() => {
  const index = hoverIndex.value
  if (index == null) return last.value
  return points.value[index] ?? last.value
})

// Identificador unico por instancia para los <defs> del degradado.
const uid = `sc-${Math.random().toString(36).slice(2, 8)}`

function onMove(event: PointerEvent): void {
  const p = points.value
  const target = event.currentTarget
  if (!p.length || !(target instanceof Element)) return

  const rect = target.getBoundingClientRect()
  const x = ((event.clientX - rect.left) / rect.width) * W
  let best = 0
  let bestDist = Infinity
  for (const pt of p) {
    const d = Math.abs(pt.x - x)
    if (d < bestDist) {
      bestDist = d
      best = pt.i
    }
  }
  hoverIndex.value = best
}

const fmt = (n: number | null | undefined): string => (n == null ? '---' : n.toFixed(1))
</script>

<template>
  <article
    class="ind-card p-4 transition-shadow duration-300"
    :class="alarm ? 'border-signal-alert/60 shadow-glow-alert' : ''"
  >
    <!-- Cabecera: nombre del sensor + estado -->
    <header class="mb-1 flex items-start justify-between gap-3">
      <div>
        <h3 class="ind-label">{{ title }}</h3>
        <p class="mt-1 flex items-baseline gap-1.5">
          <span
            class="font-mono text-3xl font-semibold tabular-nums"
            :class="alarm ? 'text-signal-alert' : 'text-slate-100'"
          >
            {{ fmt(value) }}
          </span>
          <span class="font-mono text-sm text-slate-500">{{ unit }}</span>
        </p>
      </div>

      <!-- Estado con icono + texto: nunca solo color -->
      <span
        class="flex shrink-0 items-center gap-1.5 rounded border px-2 py-1 font-mono text-[10px] uppercase tracking-wider"
        :class="
          alarm
            ? 'border-signal-alert/50 bg-signal-alert/10 text-signal-alert'
            : 'border-signal-ok/40 bg-signal-ok/10 text-signal-ok'
        "
      >
        <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
          <path
            v-if="alarm"
            d="M5 0.5 9.5 9H0.5z M5 3.5v2.2 M5 7.1v0.8"
            fill="none"
            stroke="currentColor"
            stroke-width="1.2"
            stroke-linejoin="round"
          />
          <circle v-else cx="5" cy="5" r="3.4" fill="currentColor" />
        </svg>
        {{ alarm ? 'Alarma' : 'Nominal' }}
      </span>
    </header>

    <!-- Grafica -->
    <div class="relative mt-2">
      <svg
        :viewBox="`0 0 ${W} ${H}`"
        class="w-full"
        :style="{ height: `${H}px` }"
        preserveAspectRatio="none"
        role="img"
        :aria-label="`${title}: ${fmt(value)} ${unit}`"
        @pointermove="onMove"
        @pointerleave="hoverIndex = null"
      >
        <defs>
          <linearGradient :id="uid" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" :stop-color="color" stop-opacity="0.28" />
            <stop offset="100%" :stop-color="color" stop-opacity="0" />
          </linearGradient>
        </defs>

        <!-- Rejilla recesiva -->
        <g stroke="#334155" stroke-width="1" opacity="0.35">
          <line :x1="PAD.l" :y1="PAD.t" :x2="W - PAD.r" :y2="PAD.t" />
          <line
            :x1="PAD.l"
            :y1="(H - PAD.b + PAD.t) / 2"
            :x2="W - PAD.r"
            :y2="(H - PAD.b + PAD.t) / 2"
          />
          <line :x1="PAD.l" :y1="H - PAD.b" :x2="W - PAD.r" :y2="H - PAD.b" />
        </g>

        <!-- Umbral de alarma -->
        <g v-if="thresholdY != null">
          <line
            :x1="PAD.l"
            :y1="thresholdY"
            :x2="W - PAD.r"
            :y2="thresholdY"
            stroke="#ef4444"
            stroke-width="1"
            stroke-dasharray="3 3"
            opacity="0.7"
          />
        </g>

        <path v-if="areaPath" :d="areaPath" :fill="`url(#${uid})`" />
        <path
          v-if="linePath"
          :d="linePath"
          fill="none"
          :stroke="color"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
          vector-effect="non-scaling-stroke"
        />

        <!-- Crosshair + marcador del punto activo -->
        <g v-if="active">
          <line
            v-if="hoverIndex != null"
            :x1="active.x"
            :y1="PAD.t"
            :x2="active.x"
            :y2="H - PAD.b"
            stroke="#94a3b8"
            stroke-width="1"
            opacity="0.5"
          />
          <!-- Anillo del color de la superficie: separa el marcador de la linea -->
          <circle :cx="active.x" :cy="active.y" r="5.5" fill="#111820" />
          <circle :cx="active.x" :cy="active.y" r="4" :fill="color" />
        </g>
      </svg>

      <!-- Valor del punto bajo el cursor (etiqueta directa, sin leyenda) -->
      <div
        v-if="hoverIndex != null && active"
        class="pointer-events-none absolute -top-1 rounded border border-slate-600 bg-panel-900/95 px-1.5 py-0.5 font-mono text-[10px] text-slate-200 shadow-lg"
        :style="{ left: `${(active.x / W) * 100}%`, transform: 'translateX(-50%)' }"
      >
        {{ fmt(active.v) }} {{ unit }}
      </div>
    </div>

    <footer class="mt-1 flex justify-between font-mono text-[10px] text-slate-600">
      <span>{{ min }} {{ unit }}</span>
      <span v-if="threshold != null" class="text-signal-alert/70">
        umbral {{ threshold }} {{ unit }}
      </span>
      <span>{{ max }} {{ unit }}</span>
    </footer>
  </article>
</template>
