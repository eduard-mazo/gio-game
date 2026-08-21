<script setup lang="ts">
/**
 * Consola del operario de comunicaciones.
 *
 * **No sabe de protocolos.** Pinta los campos que el enlace declara: tema,
 * registro, IOA, clase… Por eso añadir un protocolo al backend no toca esta
 * pantalla.
 *
 * El servidor tampoco corrige: una dirección equivocada se acepta y los
 * datos van a donde diga, que puede ser ningún sitio o el punto de al lado.
 * El único síntoma es la pantalla del compañero del centro de control.
 */
import { computed, ref, watch } from 'vue'

import type { CommsFrame, ConfigField } from '../contracts'

/**
 * Que trozo del panel mostrar.
 *
 * Sin valor, todo: es la vista de panel de siempre. Con valor, solo esa
 * parte, que es lo que abre cada puesto de la sala al recorrerla. Un solo
 * componente para las dos vistas: partirlo en seis habria duplicado la
 * logica de estado por el gusto de partirlo.
 */
export type CommsSection = 'protocol' | 'settings' | 'link' | 'bindings' | 'expected' | 'monitor'

interface Props {
  frames: CommsFrame[]
  section?: CommsSection
}

const props = defineProps<Props>()

/** Sin seccion se muestra todo; con seccion, solo esa. */
const shows = (part: CommsSection): boolean => !props.section || props.section === part

const emit = defineEmits<{
  selectProtocol: [domain: string, protocol: string]
  configure: [
    domain: string,
    settings: Record<string, string>,
    bindings: Record<string, Record<string, string>>,
  ]
  linkAction: [domain: string, operation: 'connect' | 'disconnect']
}>()

const selected = ref<string | null>(null)
const active = computed(
  () => props.frames.find((f) => f.domain === selected.value) ?? props.frames[0] ?? null,
)

/* Borrador local: lo escrito hasta que se pulsa «Aplicar». Se rehace al
 * cambiar de enlace o de protocolo, porque cada uno tiene sus campos. */
const settings = ref<Record<string, string>>({})
const bindings = ref<Record<string, Record<string, string>>>({})
const showExpected = ref(false)

watch(
  () => [active.value?.domain, active.value?.protocol].join('|'),
  () => {
    const frame = active.value
    if (!frame) return
    if (selected.value === null) selected.value = frame.domain
    settings.value = Object.fromEntries(frame.settings.map((f) => [f.key, f.value]))
    bindings.value = Object.fromEntries(
      frame.bindings.map((b) => [b.tag, Object.fromEntries(b.fields.map((f) => [f.key, f.value]))]),
    )
  },
  { immediate: true },
)

function apply(): void {
  if (!active.value) return
  emit('configure', active.value.domain, { ...settings.value }, { ...bindings.value })
}

function bindingValue(tag: string, field: ConfigField): string {
  return bindings.value[tag]?.[field.key] ?? field.value
}

function setBinding(tag: string, key: string, value: string): void {
  bindings.value[tag] = { ...(bindings.value[tag] ?? {}), [key]: value }
}

const down = computed(() => active.value?.health.state !== 'established')
const current = computed(() =>
  active.value?.available.find((p) => p.key === active.value?.protocol),
)

/** Columnas de la tabla de puntos: las declara el protocolo. */
const bindingColumns = computed<ConfigField[]>(() => active.value?.bindings[0]?.fields ?? [])
</script>

<template>
  <section
    class="flex min-h-0 flex-col"
    :class="section ? '' : 'ind-card h-full overflow-hidden'"
  >
    <header
      v-if="!section"
      class="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-slate-700/60 bg-panel-700/60 px-4 py-2.5"
    >
      <div>
        <h2 class="font-mono text-xs uppercase tracking-[0.2em] text-slate-300">Comunicaciones</h2>
        <p class="ind-label mt-0.5">Campo → protocolo → centro de control</p>
      </div>

      <span
        v-if="active"
        class="flex items-center gap-1.5 rounded border px-2 py-1 font-mono text-[10px] uppercase tracking-wider"
        :class="
          down
            ? 'border-signal-alert/50 bg-signal-alert/10 text-signal-alert'
            : 'border-signal-ok/40 bg-signal-ok/10 text-signal-ok'
        "
      >
        <span aria-hidden="true">{{ down ? '╍' : '━' }}</span>
        {{ active.protocol }} · {{ down ? 'sin entregar' : 'entregando' }}
      </span>
    </header>

    <div v-if="!active" class="flex flex-1 items-center justify-center p-8">
      <p class="max-w-[42ch] text-center text-sm leading-relaxed text-slate-500">
        El enlace se monta al empezar la partida. Necesita al menos un puesto de
        campo que produzca datos.
      </p>
    </div>

    <div v-else class="min-h-0 flex-1 space-y-5" :class="section ? '' : 'overflow-y-auto p-4'">
      <!-- Elección de protocolo -->
      <section v-if="shows('protocol')">
        <h3 class="ind-label mb-2">Protocolo</h3>
        <div class="grid grid-cols-1 gap-2 sm:grid-cols-2">
          <button
            v-for="p in active.available"
            :key="p.key"
            type="button"
            class="rounded border px-3 py-2 text-left transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
            :class="
              p.key === active.protocol
                ? 'border-signal-data/60 bg-signal-data/10'
                : 'border-slate-700 hover:border-slate-600'
            "
            @click="emit('selectProtocol', active.domain, p.key)"
          >
            <span class="flex items-baseline justify-between gap-2">
              <span class="font-mono text-xs text-slate-100">{{ p.name }}</span>
              <!-- «Real» vs «emulado» se dice, para que nadie se confunda -->
              <span
                class="shrink-0 rounded border px-1.5 py-px font-mono text-[9px] uppercase tracking-wider"
                :class="
                  p.transport === 'real'
                    ? 'border-signal-ok/40 text-signal-ok'
                    : 'border-slate-600 text-slate-500'
                "
              >
                {{ p.transport === 'real' ? 'pila real' : 'emulado' }}
              </span>
            </span>
            <span class="mt-0.5 block text-[11px] leading-tight text-slate-500">
              {{ p.summary }}
            </span>
          </button>
        </div>
      </section>

      <!-- Ajustes del enlace: los declara el protocolo -->
      <section v-if="shows('settings')" class="rounded border border-slate-700/60 bg-panel-900/60 p-4">
        <h3 class="ind-label mb-3">
          {{ current?.name ?? active.protocol }} · {{ active.domain }}
        </h3>

        <div class="flex flex-col gap-3">
          <div v-for="f in active.settings" :key="f.key" class="flex flex-col gap-1.5">
            <label :for="`set-${f.key}`" class="ind-label">{{ f.label }}</label>

            <select
              v-if="f.kind === 'select'"
              :id="`set-${f.key}`"
              v-model="settings[f.key]"
              class="rounded border border-slate-700 bg-panel-900 px-3 py-2 font-mono text-sm text-slate-100 focus:border-signal-data/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
            >
              <option v-for="opt in f.options" :key="opt" :value="opt">{{ opt }}</option>
            </select>

            <input
              v-else
              :id="`set-${f.key}`"
              v-model="settings[f.key]"
              :type="f.kind === 'number' ? 'text' : 'text'"
              spellcheck="false"
              autocomplete="off"
              :placeholder="f.value || 'sin configurar'"
              class="rounded border border-slate-700 bg-panel-900 px-3 py-2 font-mono text-sm text-slate-100 placeholder:text-slate-600 focus:border-signal-data/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
            />

            <p v-if="f.hint" class="font-mono text-[10px] text-slate-600">{{ f.hint }}</p>
          </div>

          <div class="flex flex-wrap gap-2 pt-1">
            <button
              type="button"
              class="rounded border border-signal-ok/60 bg-signal-ok/15 px-4 py-2 font-mono text-[11px] font-semibold uppercase tracking-wider text-signal-ok transition-colors hover:bg-signal-ok/25 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
              @click="apply"
            >
              Aplicar
            </button>
            <button
              type="button"
              class="rounded border border-slate-700 px-4 py-2 font-mono text-[11px] uppercase tracking-wider text-slate-400 transition-colors hover:border-signal-warn/50 hover:text-signal-warn focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
              @click="emit('linkAction', active.domain, 'disconnect')"
            >
              Cortar enlace
            </button>
            <button
              type="button"
              class="rounded border border-slate-700 px-4 py-2 font-mono text-[11px] uppercase tracking-wider text-slate-400 transition-colors hover:border-signal-ok/50 hover:text-signal-ok focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
              @click="emit('linkAction', active.domain, 'connect')"
            >
              Restablecer
            </button>
          </div>
        </div>
      </section>

      <!-- Contadores -->
      <section v-if="shows('link')" class="grid grid-cols-2 gap-2 sm:grid-cols-3">
        <div
          v-for="stat in [
            { label: 'Enviadas', value: String(active.counters.published), tone: 'text-slate-100' },
            {
              label: 'Recibidas',
              value: String(active.counters.received),
              tone: active.counters.received ? 'text-signal-ok' : 'text-signal-alert',
            },
            {
              label: 'Errores',
              value: String(active.counters.errors),
              tone: active.counters.errors ? 'text-signal-alert' : 'text-slate-100',
            },
          ]"
          :key="stat.label"
          class="rounded border border-slate-700/60 bg-panel-900/60 px-3 py-2"
        >
          <p class="ind-label">{{ stat.label }}</p>
          <p class="mt-0.5 font-mono text-sm tabular-nums" :class="stat.tone">{{ stat.value }}</p>
        </div>
      </section>

      <p
        v-if="shows('link') && active.counters.last_error"
        role="alert"
        class="rounded border border-signal-alert/50 bg-signal-alert/10 px-3 py-2 font-mono text-[11px] leading-relaxed text-signal-alert"
      >
        {{ active.counters.last_error }}
      </p>

      <!-- Direccionamiento por punto: columnas declaradas por el protocolo -->
      <section v-if="shows('bindings')">
        <h3 class="ind-label mb-2">Direccionamiento</h3>
        <div class="overflow-x-auto rounded border border-slate-700/60">
          <table class="w-full min-w-[520px] border-collapse">
            <thead>
              <tr class="border-b border-slate-700/60 bg-panel-900/60">
                <th class="px-3 py-1.5 text-left font-mono text-[9px] uppercase tracking-wider text-slate-500">
                  Etiqueta
                </th>
                <th
                  v-for="col in bindingColumns"
                  :key="col.key"
                  class="px-3 py-1.5 text-left font-mono text-[9px] uppercase tracking-wider text-slate-500"
                >
                  {{ col.label }}
                </th>
                <th class="px-3 py-1.5 text-right font-mono text-[9px] uppercase tracking-wider text-slate-500">
                  Enviadas
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="b in active.bindings" :key="b.tag_id" class="border-b border-slate-800 last:border-0">
                <td class="px-3 py-1.5 font-mono text-[11px] font-bold text-signal-data">
                  {{ b.tag }}
                </td>
                <td v-for="f in b.fields" :key="f.key" class="px-3 py-1.5">
                  <select
                    v-if="f.kind === 'select'"
                    :value="bindingValue(b.tag, f)"
                    :aria-label="`${f.label} de ${b.tag}`"
                    class="w-full rounded border border-slate-800 bg-panel-900 px-2 py-1 font-mono text-[11px] text-slate-200 focus:border-signal-data/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
                    @change="setBinding(b.tag, f.key, ($event.target as HTMLSelectElement).value)"
                  >
                    <option v-for="opt in f.options" :key="opt" :value="opt">{{ opt }}</option>
                  </select>
                  <input
                    v-else
                    :value="bindingValue(b.tag, f)"
                    :aria-label="`${f.label} de ${b.tag}`"
                    spellcheck="false"
                    class="w-full rounded border border-slate-800 bg-panel-900 px-2 py-1 font-mono text-[11px] text-slate-200 focus:border-signal-data/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
                    @change="setBinding(b.tag, f.key, ($event.target as HTMLInputElement).value)"
                  />
                </td>
                <td class="px-3 py-1.5 text-right font-mono text-[11px] tabular-nums text-slate-500">
                  {{ b.sent }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <!-- Lista de puntos del centro de control -->
      <section v-if="shows('expected')">
        <button
          type="button"
          class="ind-label flex items-center gap-2 hover:text-slate-300 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
          @click="showExpected = !showExpected"
        >
          <span aria-hidden="true">{{ showExpected ? '▾' : '▸' }}</span>
          Lista de puntos del centro de control
        </button>
        <p class="mt-1 font-mono text-[10px] text-slate-600">
          Cómo espera recibir el centro. Es documentación de la otra parte, no
          comprobación de lo tuyo.
        </p>

        <ul
          v-if="showExpected"
          class="mt-2 divide-y divide-slate-800 overflow-hidden rounded border border-slate-700/60"
        >
          <li
            v-for="point in active.expected"
            :key="point.tag"
            class="flex items-baseline justify-between gap-3 px-3 py-1.5"
          >
            <span class="shrink-0 font-mono text-[11px] font-bold text-slate-400">
              {{ point.tag }}
            </span>
            <span class="truncate font-mono text-[11px] text-slate-500">{{ point.address }}</span>
          </li>
        </ul>
      </section>

      <!-- Monitor de tramas, ya decodificadas -->
      <section v-if="shows('monitor')">
        <h3 class="ind-label mb-2">Monitor de tramas</h3>
        <div class="max-h-48 overflow-y-auto rounded border border-slate-700/60 bg-black/40 px-3 py-2">
          <p v-for="f in active.frames" :key="f.id" class="font-mono text-[10px] leading-[1.6]">
            <span class="text-slate-700">
              {{ new Date(f.at).toLocaleTimeString('es-ES', { hour12: false }) }}
            </span>
            <span :class="f.direction === 'publish' ? 'text-signal-warn' : 'text-signal-ok'">
              {{ f.direction === 'publish' ? '→' : '←' }}
            </span>
            <span :class="f.ok ? 'text-slate-300' : 'text-signal-alert'">{{ f.summary }}</span>
            <span class="text-slate-600"> {{ f.detail }}</span>
          </p>
          <p v-if="!active.frames.length" class="font-mono text-[10px] text-slate-700">
            Sin tráfico. Configura el direccionamiento para empezar a enviar.
          </p>
        </div>
      </section>
    </div>
  </section>
</template>
