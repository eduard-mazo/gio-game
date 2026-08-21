<script setup lang="ts">
/**
 * Ajuste de límites de alarma, desde el centro de control.
 *
 * Reajustar un punto es trabajo de sala de verdad: una maniobra programada,
 * un cambio de estación o una carga distinta piden mover un límite sin
 * parar la planta. Lo que aquí **no** se toca es la banda muerta ni el
 * retardo — son lo que impide que una señal oscilando en el límite
 * convierta la alarma en ruido, y aflojarlos sería quitarle a la alarma lo
 * que la hace creíble. Se enseñan al lado del campo, para que quien mueve
 * el punto sepa con qué está jugando.
 *
 * Tres decisiones que no son de maquetación:
 *
 * **Cada límite se manda solo.** No hay «aplicar todo». Cambiar cinco
 * límites de una tacada es exactamente el gesto que nadie repasa después.
 *
 * **El de fábrica está siempre a la vista**, y con él el botón de volver.
 * Quien afloja una alarma tiene que poder dejarla como estaba sin recordar
 * el número.
 *
 * **El margen se dice, no se supone.** Debajo de cada campo va la escala
 * del instrumento; el servidor rechaza lo que se salga de ella y aquí se
 * avisa antes de mandarlo.
 */
import { computed, ref, watch } from 'vue'

import type { AlarmRecord } from '../contracts'

interface Props {
  alarms: AlarmRecord[]
  /** Nombre del proceso, para el encabezado. */
  name: string
  open: boolean
}

const props = defineProps<Props>()

const emit = defineEmits<{
  close: []
  /** Manda un límite nuevo, o `null` para reponer el de fábrica. */
  retune: [alarm: string, setpoint: number | null]
}>()

/** Lo tecleado, por alarma. Se rellena con lo que hay puesto al abrir. */
const draft = ref<Record<string, string>>({})

watch(
  () => [props.open, props.alarms] as const,
  ([open]) => {
    if (!open) return
    for (const alarm of props.alarms) {
      draft.value[alarm.key] ??= String(alarm.setpoint)
    }
  },
  { immediate: true },
)

const rows = computed(() =>
  props.alarms.map((alarm) => {
    const typed = draft.value[alarm.key] ?? String(alarm.setpoint)
    const value = Number(typed)
    const usable = typed.trim() !== '' && Number.isFinite(value)
    const min = alarm.minimum
    const max = alarm.maximum
    const outside =
      usable && min !== null && max !== null && (value < min || value > max)
    return {
      alarm,
      typed,
      value,
      outside,
      /** Fuera de escala no se manda; igual al puesto, tampoco. */
      sendable: usable && !outside && value !== alarm.setpoint,
      moved: alarm.default_setpoint !== null && alarm.setpoint !== alarm.default_setpoint,
    }
  }),
)

const touched = computed(() => rows.value.filter((r) => r.moved).length)

function send(key: string, setpoint: number): void {
  emit('retune', key, setpoint)
}

function restore(alarm: AlarmRecord): void {
  draft.value[alarm.key] = String(alarm.default_setpoint ?? alarm.setpoint)
  emit('retune', alarm.key, null)
}

/** El punto vuelve a lo que hay puesto cuando el servidor lo confirma. */
watch(
  () => props.alarms.map((a) => `${a.key}:${a.setpoint}`).join('|'),
  () => {
    for (const alarm of props.alarms) draft.value[alarm.key] = String(alarm.setpoint)
  },
)
</script>

<template>
  <!-- El diálogo se cierra con Escape y al pinchar fuera: un panel modal
       que atrapa al operario es un panel que se opera con prisa. -->
  <div
    v-if="open"
    class="fixed inset-0 z-50 flex items-end justify-center bg-black/70 p-0 sm:items-center sm:p-6"
    role="dialog"
    aria-modal="true"
    aria-labelledby="limites-titulo"
    @click.self="emit('close')"
    @keydown.esc="emit('close')"
  >
    <div
      class="ind-card flex max-h-[88vh] w-full max-w-2xl flex-col overflow-hidden rounded-b-none sm:rounded-lg"
    >
      <header
        class="flex shrink-0 items-start justify-between gap-4 border-b border-slate-700/60 bg-panel-700/60 px-4 py-3"
      >
        <div>
          <h2 id="limites-titulo" class="font-mono text-xs uppercase tracking-[0.2em] text-slate-200">
            Límites de alarma
          </h2>
          <p class="ind-label mt-0.5 normal-case tracking-normal">
            {{ name }} · el cambio queda anotado con tu nombre y lo ve el campo
          </p>
        </div>
        <button
          type="button"
          class="shrink-0 rounded border border-slate-600 px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider text-slate-400 transition-colors hover:border-signal-data/60 hover:text-slate-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
          @click="emit('close')"
        >
          Cerrar
        </button>
      </header>

      <div class="min-h-0 flex-1 overflow-y-auto">
        <ul class="divide-y divide-slate-800">
          <li v-for="row in rows" :key="row.alarm.key" class="px-4 py-3">
            <div class="flex flex-wrap items-start justify-between gap-3">
              <div class="min-w-0">
                <p class="font-mono text-xs text-slate-200">
                  {{ row.alarm.tag }} · {{ row.alarm.label }}
                </p>
                <!-- La banda muerta se dice en la dirección en la que actúa:
                     «repone 8 A por debajo» se entiende sin traducir; «banda
                     muerta 8» hay que pensarlo cada vez. -->
                <p class="ind-label mt-0.5 normal-case tracking-normal">
                  <template v-if="row.alarm.comparison === 'high'">
                    Salta al subir del punto · repone {{ row.alarm.deadband }}
                    {{ row.alarm.unit }} por debajo
                  </template>
                  <template v-else>
                    Salta al bajar del punto · repone {{ row.alarm.deadband }}
                    {{ row.alarm.unit }} por encima
                  </template>
                  · retardo {{ row.alarm.on_delay }} s
                </p>
              </div>

              <span
                v-if="row.alarm.active"
                class="shrink-0 rounded border border-signal-alert/60 bg-signal-alert/10 px-1.5 py-0.5 font-mono text-[9px] uppercase tracking-wider text-signal-alert"
              >
                Activa ahora
              </span>
            </div>

            <div class="mt-2 flex flex-wrap items-center gap-2">
              <label class="sr-only" :for="`sp-${row.alarm.key}`">
                Punto de consigna de {{ row.alarm.tag }}
              </label>
              <input
                :id="`sp-${row.alarm.key}`"
                v-model="draft[row.alarm.key]"
                type="number"
                inputmode="decimal"
                step="any"
                class="w-28 rounded border bg-panel-900 px-2 py-1 text-right font-mono text-sm tabular-nums text-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
                :class="row.outside ? 'border-signal-alert/70' : 'border-slate-600'"
                @keydown.enter="row.sendable && send(row.alarm.key, row.value)"
              />
              <span class="font-mono text-[10px] text-slate-500">{{ row.alarm.unit }}</span>

              <button
                type="button"
                class="rounded border px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
                :class="
                  row.sendable
                    ? 'border-signal-data/60 text-signal-data hover:bg-signal-data/10'
                    : 'cursor-not-allowed border-slate-700 text-slate-600'
                "
                :disabled="!row.sendable"
                @click="send(row.alarm.key, row.value)"
              >
                Mandar
              </button>

              <button
                v-if="row.moved"
                type="button"
                class="rounded border border-slate-600 px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider text-slate-400 transition-colors hover:border-signal-warn/60 hover:text-signal-warn focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
                @click="restore(row.alarm)"
              >
                Volver a {{ row.alarm.default_setpoint }}
              </button>

              <span
                v-if="row.outside"
                class="font-mono text-[10px] text-signal-alert"
              >
                Fuera de escala: el instrumento mide de {{ row.alarm.minimum }} a
                {{ row.alarm.maximum }} {{ row.alarm.unit }}
              </span>
              <span
                v-else-if="row.moved"
                class="font-mono text-[10px] text-signal-warn"
              >
                Reajustado · de fábrica {{ row.alarm.default_setpoint }} {{ row.alarm.unit }}
              </span>
              <span
                v-else-if="row.alarm.minimum !== null"
                class="font-mono text-[10px] text-slate-600"
              >
                Escala {{ row.alarm.minimum }} – {{ row.alarm.maximum }} {{ row.alarm.unit }}
              </span>
            </div>
          </li>
        </ul>

        <p
          v-if="!rows.length"
          class="px-4 py-6 text-center font-mono text-[11px] text-slate-600"
        >
          Este proceso no vigila ninguna alarma.
        </p>
      </div>

      <footer
        class="shrink-0 border-t border-slate-700/60 bg-panel-900/60 px-4 py-2.5 font-mono text-[10px] text-slate-500"
      >
        <span v-if="touched">
          {{ touched }} límite{{ touched === 1 ? '' : 's' }} fuera de fábrica en este proceso.
        </span>
        <span v-else>Todos los límites están en su valor de fábrica.</span>
        La banda muerta y el retardo no se ajustan desde aquí: son lo que
        impide que una señal en el límite convierta la alarma en ruido.
      </footer>
    </div>
  </div>
</template>
