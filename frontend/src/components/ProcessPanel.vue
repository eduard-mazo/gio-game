<script setup lang="ts">
/**
 * Panel del operario de campo.
 *
 * Muestra las lecturas con su etiqueta ISA, los mandos y las alarmas. Nada
 * se calcula aquí: cada 200 ms llega una foto completa del servidor y esto
 * la pinta.
 *
 * Dos reglas heredadas del panel SCADA, que aquí importan más porque hay
 * cinco alarmas y nueve variables en pantalla a la vez:
 *   - el estado nunca depende solo del color: siempre lleva icono y texto;
 *   - cada magnitud tiene su propia escala, nunca un eje compartido.
 */
import { computed } from 'vue'

import LeverButton from './LeverButton.vue'
import ProcessDiagram, { type DiagramValue } from './ProcessDiagram.vue'
import SetpointInput from './SetpointInput.vue'

import type { ActuatorView, ProcessFrame, VariableView } from '../contracts'

interface Props {
  frame: ProcessFrame | null
}

const props = defineProps<Props>()

const emit = defineEmits<{
  /** El operario mueve un actuador: (clave, valor en unidades de operario). */
  actuate: [actuator: string, value: number]
}>()

const analog = computed(() => props.frame?.variables.filter((v) => v.kind === 'analog') ?? [])
const digital = computed(() => props.frame?.variables.filter((v) => v.kind === 'digital') ?? [])
const activeAlarms = computed(() => props.frame?.alarms.filter((a) => a.active) ?? [])

/**
 * Las lecturas, tal y como las quiere el sinóptico.
 *
 * El campo ve el proceso, así que nada llega nulo y la calidad la pone el
 * transmisor. El centro de control monta esta misma lista desde lo que le
 * entrega el enlace, y ahí sí hay huecos — que es la diferencia entre los
 * dos puestos y por lo que el dibujo se alimenta de una lista normalizada
 * en vez de un `ProcessFrame`.
 */
const diagramValues = computed<DiagramValue[]>(
  () =>
    props.frame?.variables.map((v) => ({
      tag: v.tag,
      value: v.value,
      unit: v.unit,
      kind: v.kind,
      minimum: v.minimum,
      maximum: v.maximum,
      precision: v.precision,
      good: v.good,
    })) ?? [],
)

const diagramAlarms = computed(
  () =>
    props.frame?.alarms.map((a) => ({
      tag: a.tag,
      setpoint: a.setpoint,
      comparison: a.comparison,
      active: a.active,
    })) ?? [],
)

/** Posición de la lectura dentro de su escala, en porcentaje. */
function fill(v: VariableView): number {
  const span = v.maximum - v.minimum || 1
  return Math.min(100, Math.max(0, ((v.value - v.minimum) / span) * 100))
}

function toggle(actuator: ActuatorView): void {
  emit('actuate', actuator.key, actuator.value >= 0.5 ? 0 : 1)
}

const priorityLabel: Record<'low' | 'medium' | 'high', string> = {
  low: 'Baja',
  medium: 'Media',
  high: 'Alta',
}
</script>

<template>
  <section class="ind-card flex h-full min-h-0 flex-col overflow-hidden">
    <header
      class="flex shrink-0 items-center justify-between border-b border-slate-700/60 bg-panel-700/60 px-4 py-2.5"
    >
      <div>
        <h2 class="font-mono text-xs uppercase tracking-[0.2em] text-slate-300">
          {{ frame?.name ?? 'Esperando proceso…' }}
        </h2>
        <p class="ind-label mt-0.5">
          Puesto de campo · ciclo {{ frame?.tick ?? 0 }} · {{ frame?.elapsed?.toFixed(0) ?? 0 }} s
        </p>
      </div>

      <span
        v-if="activeAlarms.length"
        class="flex items-center gap-1.5 rounded border border-signal-alert/50 bg-signal-alert/10 px-2 py-1 font-mono text-[10px] uppercase tracking-wider text-signal-alert"
      >
        <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
          <path
            d="M5 0.5 9.5 9H0.5z M5 3.5v2.2 M5 7.1v0.8"
            fill="none"
            stroke="currentColor"
            stroke-width="1.2"
            stroke-linejoin="round"
          />
        </svg>
        {{ activeAlarms.length }} en alarma
      </span>
      <span
        v-else
        class="flex items-center gap-1.5 rounded border border-signal-ok/40 bg-signal-ok/10 px-2 py-1 font-mono text-[10px] uppercase tracking-wider text-signal-ok"
      >
        <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
          <circle cx="5" cy="5" r="3.4" fill="currentColor" />
        </svg>
        Nominal
      </span>
    </header>

    <div v-if="!frame" class="flex flex-1 items-center justify-center p-6">
      <p class="font-mono text-xs text-slate-600">
        La planta arranca al empezar la partida.
      </p>
    </div>

    <div v-else class="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
      <!--
        El sinóptico primero. Las tarjetas de abajo dan el número exacto de
        cada señal; esto da lo que un número suelto nunca da: por dónde pasa
        el producto y qué instrumento está midiendo dónde. Estrangular la
        válvula sube la presión *aguas arriba*, y eso solo se entiende
        viendo de qué lado del símbolo está el PT.
      -->
      <ProcessDiagram
        :domain="frame.domain"
        :values="diagramValues"
        :alarms="diagramAlarms"
      />

      <!-- Lecturas analógicas: cada una con su propia escala -->
      <div class="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <article
          v-for="v in analog"
          :key="v.key"
          class="rounded border border-slate-700/60 bg-panel-900/60 p-3"
        >
          <p class="flex items-baseline justify-between">
            <span class="font-mono text-[10px] font-bold tracking-wider text-signal-data">
              {{ v.tag }}
            </span>
            <span class="ind-label normal-case tracking-normal">{{ v.label }}</span>
          </p>

          <p class="mt-1 flex items-baseline gap-1.5">
            <span class="font-mono text-2xl font-semibold tabular-nums text-slate-100">
              {{ v.value.toFixed(v.precision) }}
            </span>
            <span class="font-mono text-xs text-slate-500">{{ v.unit }}</span>
          </p>

          <!-- Barra de escala: posición dentro del rango del instrumento -->
          <div class="mt-2 h-1 overflow-hidden rounded-full bg-panel-700">
            <div
              class="h-full rounded-full bg-signal-data transition-[width] duration-200"
              :style="{ width: `${fill(v)}%` }"
            ></div>
          </div>
          <p class="mt-1 flex justify-between font-mono text-[9px] text-slate-600">
            <span>{{ v.minimum }}</span>
            <span>{{ v.maximum }} {{ v.unit }}</span>
          </p>
        </article>
      </div>

      <!-- Estados digitales: icono + texto, nunca solo color -->
      <div v-if="digital.length" class="flex flex-wrap gap-2">
        <span
          v-for="v in digital"
          :key="v.key"
          class="flex items-center gap-1.5 rounded border px-2 py-1 font-mono text-[10px] uppercase tracking-wider"
          :class="
            v.value >= 0.5
              ? 'border-signal-ok/50 bg-signal-ok/10 text-signal-ok'
              : 'border-slate-700 text-slate-500'
          "
        >
          <span aria-hidden="true">{{ v.value >= 0.5 ? '●' : '○' }}</span>
          {{ v.label }}
        </span>
      </div>

      <!-- Mandos -->
      <section>
        <h3 class="ind-label mb-2">Mandos</h3>
        <div class="space-y-2">
          <div
            v-for="a in frame.actuators"
            :key="a.key"
            class="flex items-center gap-3 rounded border border-slate-700/60 bg-panel-900/60 px-3 py-2.5"
          >
            <div class="min-w-0 flex-1">
              <p class="font-mono text-[10px] font-bold tracking-wider text-signal-data">
                {{ a.tag }}
              </p>
              <p class="font-mono text-xs text-slate-300">{{ a.label }}</p>
            </div>

            <!-- Palanca de rearme: se sujeta, no se conmuta. Actúa por
                 flanco, así que dejarla puesta no rearma dos veces. -->
            <LeverButton
              v-if="a.momentary"
              :label="a.off_label"
              :held-label="a.on_label"
              :value="a.value"
              @press="(v) => emit('actuate', a.key, v)"
            />

            <!-- Binario: interruptor -->
            <button
              v-else-if="a.kind === 'binary'"
              type="button"
              class="shrink-0 rounded border px-3 py-1.5 font-mono text-[11px] font-semibold uppercase tracking-wider transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
              :class="
                a.value >= 0.5
                  ? 'border-signal-ok/60 bg-signal-ok/15 text-signal-ok hover:bg-signal-ok/25'
                  : 'border-slate-600 bg-panel-700 text-slate-400 hover:text-slate-200'
              "
              @click="toggle(a)"
            >
              {{ a.value >= 0.5 ? a.on_label : a.off_label }}
            </button>

            <!-- Analógico: deslizador para buscar, casilla para acertar -->
            <SetpointInput
              v-else
              class="shrink-0"
              :model-value="a.value"
              :minimum="a.minimum"
              :maximum="a.maximum"
              :step="a.step"
              :unit="a.unit"
              :tag="a.tag"
              @commit="(v) => emit('actuate', a.key, v)"
            />
          </div>
        </div>
      </section>

      <!-- Alarmas: con su punto de consigna y su retardo -->
      <section>
        <h3 class="ind-label mb-2">Alarmas</h3>
        <ul class="divide-y divide-slate-800 overflow-hidden rounded border border-slate-700/60">
          <li
            v-for="al in frame.alarms"
            :key="al.key"
            class="flex items-center gap-3 px-3 py-2"
            :class="al.active ? 'bg-signal-alert/10' : 'bg-panel-900/40'"
          >
            <span
              class="shrink-0 font-mono text-xs"
              :class="al.active ? 'text-signal-alert' : 'text-slate-700'"
              aria-hidden="true"
            >
              {{ al.active ? '▲' : '—' }}
            </span>

            <div class="min-w-0 flex-1">
              <p
                class="font-mono text-xs"
                :class="al.active ? 'text-signal-alert' : 'text-slate-400'"
              >
                {{ al.tag }} · {{ al.label }}
              </p>
              <p class="font-mono text-[10px] text-slate-600">
                {{ al.comparison === 'high' ? '>' : '<' }} {{ al.setpoint }} ·
                retardo {{ al.on_delay }} s · prioridad {{ priorityLabel[al.priority] }}
              </p>
            </div>

            <span
              class="shrink-0 rounded border px-1.5 py-0.5 font-mono text-[9px] uppercase tracking-wider"
              :class="
                al.active
                  ? 'border-signal-alert/50 text-signal-alert'
                  : 'border-slate-700 text-slate-600'
              "
            >
              {{ al.active ? 'Activa' : 'Normal' }}
            </span>
          </li>
        </ul>
      </section>
    </div>
  </section>
</template>
