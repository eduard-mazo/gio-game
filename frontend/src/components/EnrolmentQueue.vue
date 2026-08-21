<script setup lang="ts">
/**
 * La cola de altas del puesto de comunicaciones.
 *
 * Es el único sitio de la partida donde se ve un equipo hablando solo. Un
 * medidor recién conectado publica su lectura desde el primer segundo, y
 * hasta que alguien lo enrute nadie lo oye: no está caído, no da error, no
 * salta ninguna alarma. Solo está fuera.
 *
 * Por eso los anunciados van arriba y con marco, y los ya enrutados abajo en
 * gris. Lo que exige trabajo se distingue de lo que ya está hecho por su
 * sitio en la pantalla, no por un color.
 */
import { computed } from 'vue'

import HintTip from './HintTip.vue'
import type { EnrolmentFrame } from '../contracts'
import { METER_STATE_LABELS } from '../lib/labels'

const props = defineProps<{ frame: EnrolmentFrame | null }>()
const emit = defineEmits<{ (e: 'route', niu: string): void }>()

const announced = computed(() => props.frame?.announced ?? [])
const routed = computed(() => props.frame?.routed ?? [])

/** Hora corta de una marca ISO. La fecha no aporta: todo es de hoy. */
function hhmmss(iso: string | null): string {
  if (!iso) return '—'
  return new Date(iso).toLocaleTimeString('es-ES', { hour12: false })
}
</script>

<template>
  <section class="ind-card flex min-h-0 flex-col overflow-hidden">
    <header
      class="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-slate-700/60 bg-panel-700/60 px-4 py-2.5"
    >
      <h2 class="font-mono text-xs uppercase tracking-[0.2em] text-slate-300">
        Altas de medida
      </h2>
      <p class="font-mono text-[10px] text-slate-600">
        {{ frame?.discovery_topic ?? 'sin cabecera' }}
      </p>
    </header>

    <div v-if="!frame" class="flex-1 p-8 text-center font-mono text-sm text-slate-600">
      La red de medida arranca con la partida.
    </div>

    <div v-else class="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
      <!-- Lo que hay que hacer -->
      <section
        class="rounded border"
        :class="announced.length ? 'border-signal-warn/50 bg-signal-warn/5' : 'border-slate-700/70'"
      >
        <header
          class="flex items-center justify-between border-b px-3 py-2"
          :class="announced.length ? 'border-signal-warn/25' : 'border-slate-700/60'"
        >
          <span
            class="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.2em]"
            :class="announced.length ? 'text-signal-warn' : 'text-slate-500'"
          >
            Anunciados sin enrutar · {{ announced.length }}
            <HintTip tip="enrolment.announced" placement="bottom" />
          </span>
        </header>

        <p v-if="!announced.length" class="px-3 py-4 text-center font-mono text-[11px] text-slate-600">
          Nadie esperando. Todo lo que publica llega a la cabecera.
        </p>

        <ul v-else class="divide-y divide-signal-warn/15">
          <li
            v-for="meter in announced"
            :key="meter.niu"
            class="flex flex-wrap items-center gap-3 px-3 py-2.5"
          >
            <div class="min-w-0 flex-1">
              <p class="font-mono text-[13px] text-slate-100">
                {{ meter.display_name }}
                <span class="text-slate-500">· NIU {{ meter.niu }}</span>
                <span
                  v-if="!meter.is_bot"
                  class="ml-1 rounded border border-signal-data/40 px-1 py-px font-mono text-[8px] uppercase tracking-wider text-signal-data"
                >
                  jugador
                </span>
              </p>
              <p class="mt-0.5 break-all font-mono text-[10px] text-slate-500">
                {{ meter.topic }}
              </p>
              <p class="mt-0.5 font-mono text-[10px] text-slate-600">
                {{ meter.premises_label }} · se anunció a las {{ hhmmss(meter.announced_at) }}
              </p>
            </div>
            <button
              type="button"
              class="shrink-0 rounded border border-signal-data/60 bg-signal-data/15 px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-signal-data transition-colors hover:bg-signal-data/25 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
              @click="emit('route', meter.niu)"
            >
              Enrutar a cabecera
            </button>
            <HintTip tip="enrolment.route" placement="left" />
          </li>
        </ul>
      </section>

      <!-- Lo que ya está hecho: en gris y sin botones -->
      <section>
        <p class="ind-label mb-2">Enrutados · {{ routed.length }}</p>
        <ul class="divide-y divide-slate-800 rounded border border-slate-700/70">
          <li
            v-for="meter in routed"
            :key="meter.niu"
            class="flex items-center gap-3 px-3 py-2"
          >
            <div class="min-w-0 flex-1">
              <p class="truncate font-mono text-[12px] text-slate-300">
                {{ meter.display_name }}
                <span class="text-slate-600">· {{ meter.niu }}</span>
              </p>
              <p class="truncate font-mono text-[10px] text-slate-600">{{ meter.topic }}</p>
            </div>
            <!-- El estado del alta no es asunto de este puesto, pero verlo
                 evita la llamada de «¿te llegó?»: se contesta mirando. -->
            <span class="shrink-0 font-mono text-[9px] uppercase tracking-wider text-slate-500">
              {{ METER_STATE_LABELS[meter.state] }}
            </span>
            <span
              v-if="meter.silent"
              class="shrink-0 rounded border border-signal-warn/40 px-1.5 py-0.5 font-mono text-[9px] uppercase tracking-wider text-signal-warn"
              title="El equipo está y la lectura no llega"
            >
              mudo
            </span>
          </li>
          <li v-if="!routed.length" class="px-3 py-4 text-center font-mono text-[11px] text-slate-600">
            Todavía no has enrutado ninguno.
          </li>
        </ul>
      </section>

      <!-- El monitor. Mismo formato que el del enlace: aquí también se ve
           salir cada trama, y con qué tema. -->
      <section>
        <p class="ind-label mb-2">Red de medida · últimas tramas</p>
        <ol class="max-h-64 overflow-y-auto rounded border border-slate-700/70 bg-black/40 font-mono text-[10px]">
          <li
            v-for="entry in frame.frames"
            :key="entry.id"
            class="border-b border-slate-800/70 px-3 py-1.5 last:border-0"
          >
            <p :class="entry.ok ? 'text-slate-300' : 'text-signal-alert'">
              <span class="text-slate-700">{{ hhmmss(entry.at) }}</span>
              {{ entry.summary }}
            </p>
            <p class="text-slate-600">{{ entry.detail }}</p>
          </li>
          <li v-if="!frame.frames.length" class="px-3 py-4 text-center text-slate-600">
            Sin tramas todavía.
          </li>
        </ol>
      </section>
    </div>
  </section>
</template>
