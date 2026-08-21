<script setup lang="ts">
import { computed, ref, watch, nextTick } from 'vue'
import SensorChart from './SensorChart.vue'
import type { TelemetryFrame } from '../contracts'
import type {
  HistoryPoint,
  LinkStatus,
  LogEntry,
  LogLevel,
} from '../composables/useSensorSocket'

interface Props {
  telemetry?: TelemetryFrame | null
  history?: HistoryPoint[]
  log?: LogEntry[]
  status?: LinkStatus
}

const props = withDefaults(defineProps<Props>(), {
  telemetry: null,
  history: () => [],
  log: () => [],
  status: 'connecting',
})

const emit = defineEmits<{
  /** El operario acciona la valvula desde el boton del panel. */
  'toggle-valve': []
}>()

/* Colores de serie validados sobre la superficie oscura #111820
 * (blue / orange del set categorico, todas las comprobaciones en verde). */
const SERIES_PRESSURE = '#3987e5'
const SERIES_TEMPERATURE = '#d95926'

const limits = computed(() => props.telemetry?.limits ?? null)

const pressureSeries = computed(() => props.history.map((h) => h.pressure))
const temperatureSeries = computed(() => props.history.map((h) => h.temperature))

const valveOpen = computed(() => props.telemetry?.valve_open ?? false)
const online = computed(() => props.status === 'online')

/* El Record sobre la union obliga a cubrir los tres estados del enlace:
 * si aparece uno nuevo, esto deja de compilar. */
const STATUS_META: Record<LinkStatus, { text: string; cls: string }> = {
  online: { text: 'En linea', cls: 'text-signal-ok border-signal-ok/40 bg-signal-ok/10' },
  connecting: {
    text: 'Conectando',
    cls: 'text-signal-warn border-signal-warn/40 bg-signal-warn/10',
  },
  offline: {
    text: 'Sin enlace',
    cls: 'text-signal-alert border-signal-alert/40 bg-signal-alert/10',
  },
}

const statusMeta = computed(() => STATUS_META[props.status])

/* --- Terminal retro: autoscroll al ultimo renglon --------------------- */
const terminal = ref<HTMLElement | null>(null)
watch(
  () => props.log.length,
  async () => {
    await nextTick()
    if (terminal.value) terminal.value.scrollTop = terminal.value.scrollHeight
  },
)

const logColor: Record<LogLevel, string> = {
  ok: 'text-signal-ok',
  alert: 'text-signal-alert',
  warn: 'text-signal-warn',
  data: 'text-emerald-400/90',
  info: 'text-slate-500',
}

/* Desglose de bits para la tabla de conversion. */
const bitWeights = [128, 64, 32, 16, 8, 4, 2, 1]
const tempBits = computed(() => (props.telemetry?.temperature_binary ?? '--------').split(''))
const pressBits = computed(() => (props.telemetry?.pressure_binary ?? '--------').split(''))
</script>

<template>
  <aside class="flex h-full min-h-0 flex-col gap-4">
    <!-- Zona de metricas: desplazable, para que el terminal nunca se salga
         de pantalla en monitores bajos. -->
    <div class="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto pr-1">
    <!-- ================= Cabecera / estado del enlace ================= -->
    <header class="ind-card flex items-center justify-between px-4 py-3">
      <div>
        <h1 class="font-mono text-sm font-semibold uppercase tracking-[0.18em] text-slate-100">
          SCADA · Planta A
        </h1>
        <p class="ind-label mt-0.5">
          Ciclo #{{ telemetry?.cycle ?? '—' }} · Muestreo 1 s
        </p>
      </div>
      <span
        class="flex items-center gap-2 rounded border px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider"
        :class="statusMeta.cls"
      >
        <span
          class="h-1.5 w-1.5 rounded-full bg-current"
          :class="online ? 'animate-pulse' : ''"
        ></span>
        {{ statusMeta.text }}
      </span>
    </header>

    <!-- ================= Sensores (una escala por tarjeta) ============ -->
    <SensorChart
      title="Presion de linea"
      unit="PSI"
      :value="telemetry?.pressure ?? null"
      :data="pressureSeries"
      :min="limits?.pressure_min ?? 0"
      :max="limits?.pressure_max ?? 100"
      :threshold="limits?.pressure_alarm ?? null"
      :color="SERIES_PRESSURE"
      :alarm="telemetry?.alarms?.pressure ?? false"
    />

    <SensorChart
      title="Temperatura de caldera"
      unit="°C"
      :value="telemetry?.temperature ?? null"
      :data="temperatureSeries"
      :min="limits?.temperature_min ?? 20"
      :max="limits?.temperature_max ?? 100"
      :threshold="limits?.temperature_alarm ?? null"
      :color="SERIES_TEMPERATURE"
      :alarm="telemetry?.alarms?.temperature ?? false"
    />

    <!-- ================= Actuador ==================================== -->
    <section class="ind-card p-4">
      <h3 class="ind-label">Actuador · Valvula V-01</h3>

      <div class="mt-3 flex items-center gap-3">
        <!-- Indicador con icono + texto: el estado nunca depende del color -->
        <div
          class="flex flex-1 items-center gap-2.5 rounded border px-3 py-2.5"
          :class="
            valveOpen
              ? 'border-signal-ok/50 bg-signal-ok/10'
              : 'border-signal-warn/50 bg-signal-warn/10'
          "
        >
          <svg
            width="18"
            height="18"
            viewBox="0 0 18 18"
            :class="valveOpen ? 'text-signal-ok' : 'text-signal-warn'"
            aria-hidden="true"
          >
            <circle
              cx="9"
              cy="9"
              r="6.5"
              fill="none"
              stroke="currentColor"
              stroke-width="1.6"
            />
            <line
              x1="9"
              y1="2.5"
              x2="9"
              y2="15.5"
              stroke="currentColor"
              stroke-width="1.6"
              :transform="valveOpen ? 'rotate(90 9 9)' : ''"
              class="origin-center transition-transform duration-300"
            />
          </svg>
          <div class="font-mono leading-tight">
            <p
              class="text-sm font-semibold"
              :class="valveOpen ? 'text-signal-ok' : 'text-signal-warn'"
            >
              {{ valveOpen ? 'ABIERTA' : 'CERRADA' }}
            </p>
            <p class="text-[10px] text-slate-500">
              bit de estado = {{ telemetry?.valve_binary ?? '-' }}
            </p>
          </div>
        </div>

        <button
          type="button"
          :disabled="!online"
          class="rounded border px-4 py-2.5 font-mono text-xs font-semibold uppercase tracking-wider transition-all duration-150 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data disabled:cursor-not-allowed disabled:border-slate-700 disabled:bg-panel-700 disabled:text-slate-600"
          :class="
            valveOpen
              ? 'border-signal-alert/60 bg-signal-alert/15 text-signal-alert hover:bg-signal-alert/25 active:translate-y-px'
              : 'border-signal-ok/60 bg-signal-ok/15 text-signal-ok hover:bg-signal-ok/25 active:translate-y-px'
          "
          @click="emit('toggle-valve')"
        >
          {{ valveOpen ? 'Cerrar' : 'Abrir' }}
        </button>
      </div>

      <p v-if="!online" class="mt-2 font-mono text-[10px] text-signal-alert">
        Sin enlace con el PLC — mando deshabilitado.
      </p>
    </section>

    <!-- ================= Conversion a binario ======================== -->
    <section class="ind-card p-4">
      <h3 class="ind-label">Conversion analogica → binaria (8 bits)</h3>

      <div class="mt-3 space-y-3">
        <!-- Temperatura -->
        <div>
          <p class="mb-1 flex items-baseline justify-between font-mono text-[10px]">
            <span class="text-slate-400">TEMPERATURA</span>
            <span class="text-slate-500">
              {{ Math.round(telemetry?.temperature ?? 0) }}<sub>10</sub> =
              <span class="text-signal-data">{{ telemetry?.temperature_binary ?? '--------' }}</span
              ><sub>2</sub>
            </span>
          </p>
          <div class="grid grid-cols-8 gap-1">
            <div
              v-for="(bit, i) in tempBits"
              :key="`t${i}`"
              class="flex flex-col items-center rounded border py-1 font-mono transition-colors duration-200"
              :class="
                bit === '1'
                  ? 'border-signal-data/60 bg-signal-data/15 text-signal-data'
                  : 'border-slate-700 bg-panel-900 text-slate-600'
              "
            >
              <span class="text-sm font-bold leading-none">{{ bit }}</span>
              <span class="mt-0.5 text-[8px] leading-none opacity-70">{{ bitWeights[i] }}</span>
            </div>
          </div>
        </div>

        <!-- Presion -->
        <div>
          <p class="mb-1 flex items-baseline justify-between font-mono text-[10px]">
            <span class="text-slate-400">PRESION</span>
            <span class="text-slate-500">
              {{ Math.round(telemetry?.pressure ?? 0) }}<sub>10</sub> =
              <span class="text-signal-data">{{ telemetry?.pressure_binary ?? '--------' }}</span
              ><sub>2</sub>
            </span>
          </p>
          <div class="grid grid-cols-8 gap-1">
            <div
              v-for="(bit, i) in pressBits"
              :key="`p${i}`"
              class="flex flex-col items-center rounded border py-1 font-mono transition-colors duration-200"
              :class="
                bit === '1'
                  ? 'border-signal-data/60 bg-signal-data/15 text-signal-data'
                  : 'border-slate-700 bg-panel-900 text-slate-600'
              "
            >
              <span class="text-sm font-bold leading-none">{{ bit }}</span>
              <span class="mt-0.5 text-[8px] leading-none opacity-70">{{ bitWeights[i] }}</span>
            </div>
          </div>
        </div>
      </div>
    </section>
    </div>

    <!-- ================= Terminal retro (siempre visible) ============= -->
    <section class="ind-card flex h-[210px] shrink-0 flex-col overflow-hidden">
      <header
        class="flex shrink-0 items-center justify-between border-b border-slate-700/60 bg-panel-700/60 px-3 py-1.5"
      >
        <span class="font-mono text-[10px] uppercase tracking-[0.18em] text-slate-400">
          bus_sensores.log
        </span>
        <span class="flex gap-1">
          <span class="h-2 w-2 rounded-full bg-slate-600"></span>
          <span class="h-2 w-2 rounded-full bg-slate-600"></span>
          <span class="h-2 w-2 rounded-full bg-signal-ok/70"></span>
        </span>
      </header>

      <div
        ref="terminal"
        class="crt-scanlines animate-flicker flex-1 overflow-y-auto bg-black/60 px-3 py-2 font-mono text-[11px] leading-[1.45]"
      >
        <p v-for="entry in log" :key="entry.id" class="whitespace-pre">
          <span class="text-slate-700">{{ entry.time }}</span>
          <span :class="logColor[entry.level]"> {{ entry.line }}</span>
        </p>
        <p class="text-emerald-400">
          <span class="text-slate-700">&gt;</span>
          <span class="ml-1 inline-block h-3 w-2 animate-pulse bg-emerald-400 align-middle"></span>
        </p>
      </div>
    </section>
  </aside>
</template>
