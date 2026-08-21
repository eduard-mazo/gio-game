<script setup lang="ts">
/**
 * Debriefing: el registro de una partida terminada.
 *
 * Un incidente no se analiza por lo que uno recuerda sino por lo que quedó
 * escrito, y por eso esta pantalla incluye los mandos **rechazados**: «¿por
 * qué no entró mi orden?» es la pregunta más repetida de cualquier repaso.
 *
 * La semilla está a la vista porque con ella y la cinta de mandos la
 * ejecución se reproduce entera, hasta el último decimal.
 */
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { ApiRequestError } from '../api/client'
import type { DebriefView as Debrief } from '../contracts'
import { formatCode } from '../lib/labels'
import { useSessionStore } from '../stores/session'

const route = useRoute()
const router = useRouter()
const session = useSessionStore()

const code = String(route.params.code ?? '').toUpperCase()
const data = ref<Debrief | null>(null)
const error = ref<string | null>(null)

onMounted(async () => {
  try {
    data.value = await session.loadDebrief(code)
  } catch (exc) {
    error.value =
      exc instanceof ApiRequestError ? exc.message : 'No se pudo cargar el registro.'
  }
})

const rejected = computed(() => data.value?.commands.filter((c) => !c.accepted) ?? [])

const severityClass: Record<'info' | 'warn' | 'alert', string> = {
  info: 'text-slate-400',
  warn: 'text-signal-warn',
  alert: 'text-signal-alert',
}

const categoryLabel: Record<string, string> = {
  alarm: 'Alarma',
  command: 'Mando',
  link: 'Enlace',
  session: 'Partida',
  fault: 'Avería',
}

const time = (iso: string) => new Date(iso).toLocaleTimeString('es-ES', { hour12: false })
</script>

<template>
  <div class="min-h-screen bg-panel-900">
    <nav
      class="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 bg-panel-800 px-5 py-2.5"
    >
      <div>
        <h1 class="font-mono text-sm font-semibold tracking-wide text-slate-100">
          Debriefing · {{ formatCode(code) }}
        </h1>
        <p class="ind-label mt-0.5">El registro, no la memoria</p>
      </div>
      <button
        type="button"
        class="rounded border border-slate-700 px-3 py-1.5 font-mono text-[11px] uppercase tracking-wider text-slate-400 transition-colors hover:border-signal-data/50 hover:text-slate-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
        @click="router.push({ name: 'lobby' })"
      >
        Vestíbulo
      </button>
    </nav>

    <main class="mx-auto max-w-[1100px] space-y-6 p-5">
      <p
        v-if="error"
        role="alert"
        class="rounded border border-signal-alert/50 bg-signal-alert/10 px-3 py-2 font-mono text-[11px] text-signal-alert"
      >
        {{ error }}
      </p>

      <template v-else-if="data">
        <!-- Cabecera: lo que hace reproducible la partida -->
        <section class="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <div
            v-for="stat in [
              { label: 'Escenario', value: data.scenario ?? 'Partida libre' },
              { label: 'Semilla', value: String(data.seed) },
              { label: 'Sucesos', value: String(data.events.length) },
              { label: 'Mandos', value: `${data.commands.length} (${rejected.length} rechazados)` },
            ]"
            :key="stat.label"
            class="ind-card px-3 py-2"
          >
            <p class="ind-label">{{ stat.label }}</p>
            <p class="mt-0.5 truncate font-mono text-sm text-slate-100">{{ stat.value }}</p>
          </div>
        </section>

        <p class="font-mono text-[10px] leading-relaxed text-slate-600">
          Con la semilla y la cinta de mandos la ejecución se reproduce entera:
          el paso del motor es fijo y el ruido de medida va sembrado con
          (semilla, ciclo, variable).
        </p>

        <!-- Sucesos -->
        <section class="ind-card overflow-hidden">
          <header class="border-b border-slate-700/60 bg-panel-700/60 px-4 py-2">
            <h2 class="ind-label">Sucesos</h2>
          </header>
          <ul class="max-h-[420px] divide-y divide-slate-800 overflow-y-auto">
            <li
              v-for="e in data.events"
              :key="e.id"
              class="flex flex-wrap items-baseline gap-2 px-4 py-1.5 font-mono text-[11px]"
            >
              <span class="text-slate-700">{{ time(e.at) }}</span>
              <span class="rounded border border-slate-700 px-1.5 text-[9px] uppercase text-slate-500">
                {{ categoryLabel[e.category] ?? e.category }}
              </span>
              <span v-if="e.domain" class="text-[9px] uppercase text-slate-600">{{ e.domain }}</span>
              <span class="min-w-0 flex-1" :class="severityClass[e.severity]">{{ e.text }}</span>
            </li>
            <li v-if="!data.events.length" class="px-4 py-3 font-mono text-[11px] text-slate-600">
              Sin sucesos registrados.
            </li>
          </ul>
        </section>

        <!-- Cinta de mandos, rechazos incluidos -->
        <section class="ind-card overflow-hidden">
          <header class="border-b border-slate-700/60 bg-panel-700/60 px-4 py-2">
            <h2 class="ind-label">Cinta de mandos</h2>
          </header>
          <div class="max-h-[420px] overflow-y-auto">
            <table class="w-full border-collapse">
              <thead class="sticky top-0 bg-panel-900/95">
                <tr class="border-b border-slate-700/60">
                  <th class="px-4 py-1.5 text-left font-mono text-[9px] uppercase tracking-wider text-slate-500">Ciclo</th>
                  <th class="px-3 py-1.5 text-left font-mono text-[9px] uppercase tracking-wider text-slate-500">Origen</th>
                  <th class="px-3 py-1.5 text-left font-mono text-[9px] uppercase tracking-wider text-slate-500">Mando</th>
                  <th class="px-3 py-1.5 text-right font-mono text-[9px] uppercase tracking-wider text-slate-500">Valor</th>
                  <th class="px-4 py-1.5 text-left font-mono text-[9px] uppercase tracking-wider text-slate-500">Resultado</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="c in data.commands"
                  :key="c.id"
                  class="border-b border-slate-800 last:border-0"
                  :class="c.accepted ? '' : 'bg-signal-alert/5'"
                >
                  <td class="px-4 py-1.5 font-mono text-[11px] tabular-nums text-slate-500">{{ c.tick }}</td>
                  <td class="px-3 py-1.5 font-mono text-[11px] text-slate-500">{{ c.kind }}</td>
                  <td class="px-3 py-1.5 font-mono text-[11px] text-slate-200">{{ c.actuator }}</td>
                  <td class="px-3 py-1.5 text-right font-mono text-[11px] tabular-nums text-slate-300">
                    {{ c.value }}
                  </td>
                  <td class="px-4 py-1.5 font-mono text-[11px]">
                    <span v-if="c.accepted" class="text-signal-ok">Aceptado</span>
                    <span v-else class="text-signal-alert">Rechazado · {{ c.reason }}</span>
                  </td>
                </tr>
                <tr v-if="!data.commands.length">
                  <td colspan="5" class="px-4 py-3 font-mono text-[11px] text-slate-600">
                    Nadie mandó nada.
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>

      <p v-else class="font-mono text-xs text-slate-600">Cargando el registro…</p>
    </main>
  </div>
</template>
