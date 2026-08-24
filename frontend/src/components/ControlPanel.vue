<script setup lang="ts">
/**
 * Puesto del centro de control.
 *
 * Lo que se ve aquí es **lo que el enlace ha conseguido entregar**, no el
 * estado real de la planta. Hoy el enlace es directo y coinciden; cuando la
 * Fase 5 meta un protocolo en medio, la diferencia entre ambas cosas será
 * el trabajo del operario de comunicaciones — y esta pantalla ya está
 * escrita para mostrarla.
 */
import { computed, onBeforeUnmount, ref, watch } from 'vue'

import AlarmLimits from './AlarmLimits.vue'
import LeverButton from './LeverButton.vue'
import ProcessDiagram, { type DiagramValue } from './ProcessDiagram.vue'
import QualityValue from './QualityValue.vue'
import SetpointInput from './SetpointInput.vue'
import SensorChart from './SensorChart.vue'
import type {
  ActuatorView,
  AlarmRecord,
  CommandResult,
  ControlFrame,
  EventRecord,
} from '../contracts'

/**
 * Que trozo del panel mostrar.
 *
 * Sin valor, todo: la vista de panel de siempre. Con valor, solo esa parte,
 * que es lo que abre cada consola de la sala al recorrerla.
 */
export type ControlSection = 'alarms' | 'trends' | 'mimic' | 'commands' | 'events'

interface Props {
  frame: ControlFrame | null
  events: EventRecord[]
  /** Mandos que puede emitir este puesto, tomados del proceso supervisado. */
  actuators: ActuatorView[]
  /** Acuses recibidos, el más reciente primero. */
  results: CommandResult[]
  section?: ControlSection
}

const props = defineProps<Props>()

/** Sin sección se muestra todo; con sección, solo esa. */
const shows = (part: ControlSection): boolean => !props.section || props.section === part

const emit = defineEmits<{
  /** Reconoce una alarma concreta. Nunca todas a la vez. */
  ack: [alarm: string]
  /** Emite un mando supervisor hacia el campo. */
  command: [actuator: string, value: number]
  /** Reajusta el límite de una alarma; `null` repone el de fábrica. */
  retune: [alarm: string, setpoint: number | null]
}>()

/**
 * El ajuste de límites vive en un diálogo, no en la lista.
 *
 * En la lista de alarmas se lee lo que está pasando, y ahí un campo de
 * texto editable al lado de cada línea es una invitación a tocar el límite
 * en caliente en vez de atender lo que ha saltado. Se abre a propósito,
 * desde un botón que dice lo que es.
 */
const limitsOpen = ref(false)

/** Cuántos límites están fuera de su valor de fábrica ahora mismo. */
const retuned = computed(
  () =>
    props.frame?.alarms.filter(
      (a) => a.default_setpoint !== null && a.setpoint !== a.default_setpoint,
    ).length ?? 0,
)

/* Reloj compartido: sin él las antigüedades se quedarían congeladas entre
 * frame y frame, que es justo cuando importa verlas subir. */
const now = ref(Date.now())
const clock = setInterval(() => (now.value = Date.now()), 1000)
onBeforeUnmount(() => clearInterval(clock))

const HISTORY = 90
const history = ref<Record<string, number[]>>({})

// Solo entran al histórico los valores en los que se puede confiar: una
// lectura mala o sin enlace rompe la línea en vez de falsear la tendencia.
watch(
  () => props.frame,
  (frame) => {
    if (!frame) return
    for (const tag of frame.tags) {
      if (tag.value === null || tag.quality === 'bad' || tag.quality === 'not_connected') continue
      const series = (history.value[tag.tag_id] ??= [])
      series.push(tag.value)
      if (series.length > HISTORY) series.shift()
    }
  },
  { deep: false },
)

const analog = computed(() => props.frame?.tags.filter((t) => t.kind === 'analog') ?? [])

/**
 * Cuándo esta pantalla da un dato por viejo.
 *
 * El servidor usa el doble del periodo esperado, que para el enlace directo
 * son 0,4 s. Aquí ese mismo número no vale, y copiarlo era el error: entre
 * el sello de origen y esta pantalla hay una red y un navegador, así que
 * cualquier tirón de 400 ms —una pestaña que el navegador ralentiza, medio
 * segundo de latencia en un túnel— pintaba de naranja media consola y se
 * normalizaba sola un segundo después.
 *
 * Esta comprobación no está para repetir la regla de calidad del enlace:
 * eso ya lo hace el servidor, que sí ve el enlace. Está de red de seguridad
 * para cuando deja de llegar TODO —el enlace muere, el servidor se cae, la
 * partida se pausa— y la última foto se quedaría diciendo «buena» para
 * siempre. Para eso, dos segundos de suelo sobran y no delatan al mensajero.
 *
 * Y no es cosmético: una consola que grita cuando no pasa nada enseña a no
 * mirar el color, que es justo lo contrario de lo que este puesto entrena.
 */
const CLIENT_STALE_FLOOR = 2
const staleAfter = computed(() =>
  Math.max((props.frame?.link.expected_period ?? 0.2) * 2, CLIENT_STALE_FLOOR),
)

/** Alarmas que exigen atención: activas o repuestas sin reconocer. */
const pending = computed(
  () => props.frame?.alarms.filter((a) => a.state !== 'norm') ?? [],
)

/**
 * El sinóptico, alimentado por lo que el enlace ha entregado.
 *
 * Aquí está la diferencia con el puesto de campo, y es toda la aplicación
 * en una línea: cuando el enlace cae, `value` llega nulo y el dibujo pinta
 * huecos en vez de números. El campo sigue viendo su proceso; el centro ve
 * que no ve. Si este sinóptico se alimentara del estado del motor, un
 * enlace roto sería invisible desde la única pantalla que debería notarlo.
 *
 * Un dato viejo tampoco es un dato bueno: si el sello de origen ha
 * envejecido más del doble del periodo esperado, se marca como malo y el
 * globo se apaga, aunque el número siga ahí.
 */
const diagramValues = computed<DiagramValue[]>(() => {
  const frame = props.frame
  if (!frame) return []
  const limit = staleAfter.value * 1000
  return frame.tags.map((t) => {
    const age = t.source_ts ? now.value - Date.parse(t.source_ts) : Infinity
    return {
      tag: t.tag,
      value: t.value,
      unit: t.unit,
      kind: t.kind,
      minimum: t.minimum,
      maximum: t.maximum,
      precision: t.precision,
      good: t.quality === 'good' && age <= limit,
    }
  })
})

const diagramAlarms = computed(
  () =>
    props.frame?.alarms.map((a) => ({
      tag: a.tag,
      setpoint: a.setpoint,
      comparison: a.comparison,
      active: a.active,
    })) ?? [],
)

/** Umbral de la alarma que vigila esta señal, si la hay. */
function threshold(tagName: string): number | null {
  return props.frame?.alarms.find((a) => a.tag === tagName)?.setpoint ?? null
}

function alarmed(tagName: string): boolean {
  return props.frame?.alarms.some((a) => a.tag === tagName && a.active) ?? false
}

const stateLabel: Record<AlarmRecord['state'], string> = {
  norm: 'Normal',
  unack: 'Sin reconocer',
  acked: 'Reconocida',
  rtn_unack: 'Repuesta, sin ver',
}

const stateClass: Record<AlarmRecord['state'], string> = {
  norm: 'border-slate-700 text-slate-600',
  unack: 'border-signal-alert/60 bg-signal-alert/10 text-signal-alert',
  acked: 'border-signal-warn/50 bg-signal-warn/10 text-signal-warn',
  rtn_unack: 'border-signal-data/50 bg-signal-data/10 text-signal-data',
}

const linkLabel: Record<string, string> = {
  established: 'Establecido',
  degraded: 'Degradado',
  down: 'Caído',
}

const outcomeLabel: Record<CommandResult['outcome'], string> = {
  delivered: 'Entregado',
  rejected: 'Rechazado',
  unconfirmed: 'Sin confirmar',
}

const outcomeClass: Record<CommandResult['outcome'], string> = {
  delivered: 'border-signal-ok/50 bg-signal-ok/10 text-signal-ok',
  rejected: 'border-signal-alert/60 bg-signal-alert/10 text-signal-alert',
  unconfirmed: 'border-signal-warn/50 bg-signal-warn/10 text-signal-warn',
}

const eventColor: Record<'info' | 'warn' | 'alert', string> = {
  info: 'text-slate-400',
  warn: 'text-signal-warn',
  alert: 'text-signal-alert',
}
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
        <h2 class="font-mono text-xs uppercase tracking-[0.2em] text-slate-300">
          {{ frame?.name ?? 'Centro de control' }}
        </h2>
        <p class="ind-label mt-0.5">Supervisión · datos entregados por el enlace</p>
      </div>

      <!-- Salud del enlace: icono + texto, nunca solo color -->
      <span
        v-if="frame"
        class="flex items-center gap-1.5 rounded border px-2 py-1 font-mono text-[10px] uppercase tracking-wider"
        :class="
          frame.link.state === 'established'
            ? 'border-signal-ok/40 bg-signal-ok/10 text-signal-ok'
            : 'border-signal-alert/50 bg-signal-alert/10 text-signal-alert'
        "
      >
        <span aria-hidden="true">{{ frame.link.state === 'established' ? '━' : '╍' }}</span>
        Enlace {{ linkLabel[frame.link.state] }} · {{ frame.link.protocol }}
      </span>
    </header>

    <div v-if="!frame" class="flex flex-1 items-center justify-center p-6">
      <p class="font-mono text-xs text-slate-600">Esperando datos…</p>
    </div>

    <div v-else-if="!frame.tags.length" class="flex flex-1 items-center justify-center p-8">
      <p class="max-w-[42ch] text-center text-sm leading-relaxed text-slate-500">
        Este dominio no tiene proceso en marcha. Necesita un operario de campo
        que lo opere para que empiecen a llegar datos.
      </p>
    </div>

    <div v-else class="min-h-0 flex-1 space-y-5" :class="section ? '' : 'overflow-y-auto p-4'">
      <!-- Alarmas primero: es lo que exige acción -->
      <section v-if="shows('alarms')">
        <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h3 class="ind-label">
            Alarmas
            <span v-if="pending.length" class="text-signal-alert">· {{ pending.length }} pendientes</span>
          </h3>

          <button
            type="button"
            class="rounded border px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
            :class="
              retuned
                ? 'border-signal-warn/60 bg-signal-warn/10 text-signal-warn hover:bg-signal-warn/20'
                : 'border-slate-600 text-slate-400 hover:border-signal-data/60 hover:text-signal-data'
            "
            :disabled="!frame"
            @click="limitsOpen = true"
          >
            Límites<span v-if="retuned"> · {{ retuned }} reajustado{{ retuned === 1 ? '' : 's' }}</span>
          </button>
        </div>

        <AlarmLimits
          :open="limitsOpen"
          :alarms="frame?.alarms ?? []"
          :name="frame?.name ?? ''"
          @close="limitsOpen = false"
          @retune="(alarm, setpoint) => emit('retune', alarm, setpoint)"
        />

        <ul
          v-if="pending.length"
          class="divide-y divide-slate-800 overflow-hidden rounded border border-slate-700/60"
        >
          <li
            v-for="al in pending"
            :key="al.key"
            class="flex flex-wrap items-center gap-3 px-3 py-2.5"
            :class="al.active ? 'bg-signal-alert/10' : 'bg-panel-900/40'"
          >
            <span
              class="shrink-0 font-mono text-xs"
              :class="al.active ? 'text-signal-alert' : 'text-signal-data'"
              aria-hidden="true"
            >
              {{ al.active ? '▲' : '▽' }}
            </span>

            <div class="min-w-0 flex-1">
              <p class="font-mono text-xs text-slate-200">{{ al.tag }} · {{ al.label }}</p>
              <p class="font-mono text-[10px] text-slate-600">
                {{ al.comparison === 'high' ? '>' : '<' }} {{ al.setpoint }} ·
                <template v-if="al.acked_by">reconocida por {{ al.acked_by }}</template>
                <template v-else>prioridad {{ al.priority }}</template>
              </p>
            </div>

            <span
              class="shrink-0 rounded border px-1.5 py-0.5 font-mono text-[9px] uppercase tracking-wider"
              :class="stateClass[al.state]"
            >
              {{ stateLabel[al.state] }}
            </span>

            <!-- Una por una: sin «reconocer todo». Ese botón convierte el
                 reconocimiento en un reflejo y vacía la lista sin leerla. -->
            <button
              v-if="al.state === 'unack' || al.state === 'rtn_unack'"
              type="button"
              class="shrink-0 rounded border border-slate-600 px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider text-slate-300 transition-colors hover:border-signal-data/60 hover:text-signal-data focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
              @click="emit('ack', al.key)"
            >
              Reconocer
            </button>
          </li>
        </ul>

        <p v-else class="rounded border border-slate-700/60 bg-panel-900/40 px-3 py-2.5 font-mono text-[11px] text-slate-600">
          Sin alarmas pendientes.
        </p>
      </section>

      <!-- Tendencias: una escala por gráfica, nunca un eje compartido -->
      <section v-if="shows('trends') && analog.length">
        <h3 class="ind-label mb-2">Tendencias</h3>
        <div class="grid grid-cols-1 gap-3 xl:grid-cols-2">
          <SensorChart
            v-for="tag in analog"
            :key="tag.tag_id"
            :title="`${tag.tag} · ${tag.label}`"
            :unit="tag.unit"
            :value="tag.value"
            :data="history[tag.tag_id] ?? []"
            :min="tag.minimum"
            :max="tag.maximum"
            :threshold="threshold(tag.tag)"
            :alarm="alarmed(tag.tag)"
          />
        </div>
      </section>

      <!-- El sinóptico y, debajo, la tabla que lo respalda -->
      <section v-if="shows('mimic')">
        <ProcessDiagram
          class="mb-3"
          :domain="frame.domain"
          :values="diagramValues"
          :alarms="diagramAlarms"
          :title="`Sinoptico · ${frame.name}`"
        />

        <h3 class="ind-label mb-2">Puntos</h3>
        <div class="overflow-x-auto rounded border border-slate-700/60">
          <table class="w-full min-w-[420px] border-collapse">
            <thead>
              <tr class="border-b border-slate-700/60 bg-panel-900/60">
                <th class="px-3 py-1.5 text-left font-mono text-[9px] uppercase tracking-wider text-slate-500">Etiqueta</th>
                <th class="px-3 py-1.5 text-left font-mono text-[9px] uppercase tracking-wider text-slate-500">Señal</th>
                <th class="px-3 py-1.5 text-right font-mono text-[9px] uppercase tracking-wider text-slate-500">Valor</th>
                <th class="px-3 py-1.5 text-right font-mono text-[9px] uppercase tracking-wider text-slate-500">Origen</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="tag in frame.tags"
                :key="tag.tag_id"
                class="border-b border-slate-800 last:border-0"
              >
                <td class="px-3 py-1.5 font-mono text-[11px] font-bold text-signal-data">
                  {{ tag.tag }}
                </td>
                <td class="px-3 py-1.5 font-mono text-[11px] text-slate-400">{{ tag.label }}</td>
                <td class="px-3 py-1.5 text-right">
                  <QualityValue :tag="tag" :now="now" :stale-after="staleAfter" />
                </td>
                <td class="px-3 py-1.5 text-right font-mono text-[10px] text-slate-600">
                  {{ tag.source_ts ? new Date(tag.source_ts).toLocaleTimeString('es-ES', { hour12: false }) : '—' }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <!-- Mandos supervisores: bajan por el mismo enlace, al revés -->
      <section v-if="shows('commands') && actuators.length">
        <h3 class="ind-label mb-2">Mandos supervisores</h3>
        <p class="mb-2 font-mono text-[10px] text-slate-600">
          Recorren el mismo enlace que los datos, en sentido contrario. Si no
          llegan, se dice — a diferencia de las lecturas.
        </p>

        <div class="space-y-2">
          <div
            v-for="a in actuators"
            :key="a.key"
            class="flex items-center gap-3 rounded border border-slate-700/60 bg-panel-900/60 px-3 py-2.5"
          >
            <div class="min-w-0 flex-1">
              <p class="font-mono text-[10px] font-bold tracking-wider text-signal-data">
                {{ a.tag }}
              </p>
              <p class="font-mono text-xs text-slate-300">{{ a.label }}</p>
            </div>

            <!-- El rearme también se sujeta desde la sala: el mando sale
                 al apretar y el de soltar, al soltar. Los dos recorren el
                 enlace, y si el segundo no llega se ve en los acuses. -->
            <LeverButton
              v-if="a.momentary"
              :label="a.off_label"
              :held-label="a.on_label"
              :value="a.value"
              @press="(v) => emit('command', a.key, v)"
            />

            <button
              v-else-if="a.kind === 'binary'"
              :id="`sup-${a.key}`"
              type="button"
              class="shrink-0 rounded border border-slate-600 px-3 py-1.5 font-mono text-[11px] uppercase tracking-wider text-slate-300 transition-colors hover:border-signal-data/60 hover:text-signal-data focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
              @click="emit('command', a.key, a.value >= 0.5 ? 0 : 1)"
            >
              {{ a.value >= 0.5 ? a.off_label : a.on_label }}
            </button>

            <!--
              Barra y casilla. La barra sirve para buscar; la casilla, para
              mandar 4,3 bar sin jugarse la punteria contra un deslizador de
              cincuenta posiciones. Y lo que se ve mientras se teclea NO es
              la posicion del proceso: por eso la casilla cambia de color
              hasta que se valida.
            -->
            <SetpointInput
              v-else
              class="shrink-0"
              :model-value="a.value"
              :minimum="a.minimum"
              :maximum="a.maximum"
              :step="a.step"
              :unit="a.unit"
              :tag="a.tag"
              @commit="(v) => emit('command', a.key, v)"
            />
          </div>
        </div>

        <!-- Acuses: siempre hay uno, salga bien o mal -->
        <ul v-if="results.length" class="mt-2 space-y-1">
          <li
            v-for="(r, i) in results.slice(0, 4)"
            :key="`${r.at}-${i}`"
            data-acuse
            class="flex flex-wrap items-baseline gap-2 rounded border px-2.5 py-1.5 font-mono text-[10px]"
            :class="outcomeClass[r.outcome]"
          >
            <span class="font-bold uppercase tracking-wider">{{ outcomeLabel[r.outcome] }}</span>
            <span>{{ r.tag }} = {{ r.value }}</span>
            <span class="opacity-70">· {{ r.protocol }} ·</span>
            <span class="min-w-0 flex-1 opacity-90">{{ r.detail }}</span>
          </li>
        </ul>
      </section>

      <!-- Registro de sucesos -->
      <section v-if="shows('events')">
        <h3 class="ind-label mb-2">Sucesos</h3>
        <div class="max-h-40 overflow-y-auto rounded border border-slate-700/60 bg-black/40 px-3 py-2">
          <p v-for="ev in events" :key="ev.id" class="font-mono text-[11px] leading-[1.5]">
            <span class="text-slate-700">
              {{ new Date(ev.at).toLocaleTimeString('es-ES', { hour12: false }) }}
            </span>
            <span :class="eventColor[ev.severity]"> {{ ev.text }}</span>
          </p>
          <p v-if="!events.length" class="font-mono text-[11px] text-slate-700">
            Sin sucesos todavía.
          </p>
        </div>
      </section>
    </div>
  </section>
</template>
