<script setup lang="ts">
/**
 * El valle: dónde está lo que no se puede medir.
 *
 * El panel de medida avanzada ya contesta **cuánto** se pierde. Esta
 * pantalla contesta la otra mitad de la pregunta, que es la que mueve a
 * alguien de la silla: **a dónde mando la cuadrilla**. Por eso no es un
 * mapa con chinchetas sino una hoja de ruta — la lista de la izquierda va
 * de peor a mejor y el mapa es la explicación de por qué.
 *
 * Las bandas
 * ----------
 * De la planta a cada barrio sale una banda cuyo **ancho total es lo que
 * se entregó** y cuyo **núcleo macizo es lo que se midió**. La diferencia
 * queda a la vista como una vaina hueca alrededor del núcleo: es «lo real
 * contra lo medido», el tema del simulador entero, dibujado sobre la
 * geografía. Se sigue la vaina más gorda y ahí se va.
 *
 * Son dos tramos y no tres. El desglose entre «sin medida» y «sin leer»
 * cabría como una tercera banda concéntrica, igual que en la barra del
 * balance, pero a cuatro píxeles de ancho las tres se convierten en barro:
 * el tercer número lo dice la ficha de la derecha, con palabras.
 *
 * El descubrimiento pasa aquí
 * ---------------------------
 * Un medidor anunciado NO sale en el mapa, por la misma razón por la que
 * no sale en la trama: para la cabecera todavía no existe. Aparece en el
 * instante en que comunicaciones lo enruta, como un cuadro hueco de trazo
 * discontinuo en su barrio, y se resuelve ahí mismo. Ver el punto nuevo
 * encenderse en el valle es lo que convierte un alta en un sitio.
 *
 * El color nunca va solo: cada marca dice su estado por forma —hueca,
 * maciza, con aro— además de por tinta, la hoja de ruta lo repite en
 * texto y la ficha lo escribe entero.
 */
import { computed, ref } from 'vue'

import HintTip from './HintTip.vue'
import type { AmiFrame, BarrioBalance, Domain, MeterView, ValleyMap } from '../contracts'
import { DOMAIN_LABELS, METER_STATE_LABELS, lossVerdict } from '../lib/labels'
import { canvas, polyline, projector, ribbon, ring, riverSide, scaleBar } from '../lib/valle'

const props = defineProps<{ map: ValleyMap | null; frame: AmiFrame | null }>()
const emit = defineEmits<{ (e: 'authorize', niu: string, allow: boolean): void }>()

const ORDER: readonly Domain[] = ['energy', 'water', 'gas']

/**
 * El servicio que se está mirando.
 *
 * Uno cada vez, y no los tres a la vez. Tres redes superpuestas sobre el
 * mismo valle no se leen: lo que se busca es de dónde sale ESTE caudal y
 * dónde se queda, y eso es una red.
 */
const domain = ref<Domain>('water')
const selectedNiu = ref<string | null>(null)
const selectedBarrio = ref<string | null>(null)

const WIDTH = 1000
const box = computed(() => (props.map ? canvas(props.map, WIDTH) : { width: WIDTH, height: WIDTH }))
const project = computed(() => (props.map ? projector(props.map, WIDTH) : null))
const bar = computed(() => (props.map ? scaleBar(props.map, WIDTH) : { km: 1, px: 100 }))

const site = computed(() => props.map?.sites.find((s) => s.domain === domain.value) ?? null)

/** La hoja de ruta: los barrios de este servicio, peor primero. Ya viene ordenada. */
const rows = computed<BarrioBalance[]>(() =>
  (props.frame?.barrios ?? []).filter((b) => b.domain === domain.value),
)

/** Solo lo que la cabecera ve. Un anunciado no está en este mapa porque no existe para ella. */
const meters = computed<MeterView[]>(() => props.frame?.meters ?? [])

const selectedMeter = computed(() => meters.value.find((m) => m.niu === selectedNiu.value) ?? null)
const selectedRows = computed(() =>
  selectedBarrio.value
    ? (props.frame?.barrios ?? []).filter((b) => b.barrio === selectedBarrio.value)
    : [],
)

const pending = computed(() => meters.value.filter((m) => m.state === 'pending'))

// --- Las bandas -------------------------------------------------------------

// El valle mide mil unidades de ancho y hay diecisiete bandas saliendo del
// mismo sitio: por encima de diez, la red tapa el mapa que explica.
const MIN_W = 1.5
const MAX_W = 9

const peak = computed(() => Math.max(...rows.value.map((r) => r.delivered), 0.0001))

/**
 * Ancho de banda por caudal entregado.
 *
 * Por la raíz y no lineal: el ancho se lee como área, y un barrio que
 * entrega diez veces más que otro no puede ocupar diez veces el valle o
 * tapa todo lo demás.
 */
function bandWidth(row: BarrioBalance): number {
  return MIN_W + (MAX_W - MIN_W) * Math.sqrt(Math.max(0, row.delivered) / peak.value)
}

/** El núcleo: la parte del ancho que sí está medida. */
function coreWidth(row: BarrioBalance): number {
  const share = Math.min(1, Math.max(0, row.measured / Math.max(row.delivered, 0.0001)))
  return bandWidth(row) * share
}

/**
 * De qué es la vaina.
 *
 * Se pinta de la causa que manda, y la otra queda en la ficha. Rojo es
 * consumo que nadie contó —se arregla con una visita—; ocre es un medidor
 * que dejó de publicar, que se arregla con una antena. Mandar a la
 * cuadrilla a lo segundo es el error clásico y por eso no comparten tinta.
 */
function sheathClass(row: BarrioBalance): string {
  return row.unread > row.missing ? 'stroke-balance-mudo' : 'stroke-balance-hurtado'
}

function path(row: BarrioBalance): string {
  const to = project.value
  if (!to || !site.value || !props.map) return ''
  return ribbon(site.value.location, row.location, props.map.river, to)
}

// --- Las marcas -------------------------------------------------------------

type Mark = 'pending' | 'authorized' | 'unread' | 'rejected'

function markOf(meter: MeterView): Mark {
  if (meter.state === 'pending') return 'pending'
  if (meter.state === 'rejected') return 'rejected'
  return meter.silent ? 'unread' : 'authorized'
}

const MARK_CLASS: Record<Mark, string> = {
  // Hueco y discontinuo: está ahí y todavía no cuenta para nada.
  pending: 'fill-none stroke-signal-warn',
  authorized: 'fill-balance-medido stroke-balance-medido',
  unread: 'fill-none stroke-balance-mudo',
  rejected: 'fill-balance-hurtado stroke-balance-hurtado',
}

const MARK_WORD: Record<Mark, string> = {
  pending: 'Pendiente de alta',
  authorized: 'Medido',
  unread: 'Sin leer',
  rejected: 'Sin medida',
}

function at(meter: MeterView): { x: number; y: number } {
  return project.value?.(meter.location) ?? { x: 0, y: 0 }
}

/** Dos topónimos a menos de esto no se leen: se leen como uno mal impreso. */
const LABEL_GAP = 17

/**
 * Los topónimos, hacia afuera y sin pisarse.
 *
 * Debajo del centroide, diecisiete nombres se amontonan justo en el eje del
 * valle, que es donde están los barrios. Echándolos hacia su ladera se
 * separan casi solos y además dicen de qué margen del río es cada uno, que
 * es información y no maquetación.
 *
 * Casi solos: Aranjuez y Manrique, o Laureles y La América, están de verdad
 * a un kilómetro. A esos los baja el desapelotonado, columna por columna.
 * Mover un rótulo unos píxeles es la libertad que se toma cualquier plano; a
 * la marca no se le toca ni uno, porque esa sí es un dato.
 */
const labels = computed(() => {
  const to = project.value
  const river = props.map?.river
  if (!to || !river) return []
  const items = rows.value.map((row) => {
    const p = to(row.location)
    const side = riverSide(row.location, river)
    return {
      key: row.barrio,
      text: row.label,
      side,
      x: p.x + side * 14,
      y: p.y + 4,
      anchor: side < 0 ? ('end' as const) : ('start' as const),
    }
  })
  for (const side of [-1, 1]) {
    const column = items.filter((i) => i.side === side).sort((a, b) => a.y - b.y)
    for (let i = 1; i < column.length; i += 1) {
      const previous = column[i - 1]
      const current = column[i]
      if (previous && current && current.y - previous.y < LABEL_GAP) {
        current.y = previous.y + LABEL_GAP
      }
    }
  }
  return items
})

const sitePoint = computed(() => {
  const s = site.value
  const to = project.value
  return s && to ? to(s.location) : null
})

/** Lo mismo para la planta: si está pegada al borde, el rótulo se va adentro. */
const siteLabel = computed(() => {
  const p = sitePoint.value
  if (!p) return null
  const inward = p.x > WIDTH * 0.6
  return { x: p.x + (inward ? -18 : 18), y: p.y + 5, anchor: inward ? 'end' : 'start' } as const
})

function pick(meter: MeterView): void {
  selectedNiu.value = selectedNiu.value === meter.niu ? null : meter.niu
  selectedBarrio.value = selectedNiu.value ? meter.barrio : null
}

function pickBarrio(key: string): void {
  selectedBarrio.value = selectedBarrio.value === key ? null : key
  selectedNiu.value = null
}

function demandOf(meter: MeterView, d: Domain) {
  return meter.demand.find((x) => x.domain === d)
}

function ringPath(points: ValleyMap['ridge']): string {
  const to = project.value
  return to ? ring(points, to) : ''
}

function linePath(points: ValleyMap['river']): string {
  const to = project.value
  return to ? polyline(points, to) : ''
}

/** El rótulo del río va a media altura, donde la línea es más larga y recta. */
const riverAnchor = computed(() => {
  const to = project.value
  const river = props.map?.river
  if (!to || !river || river.length === 0) return null
  const p = river[Math.floor(river.length / 2)]
  return p ? to(p) : null
})
</script>

<template>
  <section class="ind-card flex min-h-0 flex-col overflow-hidden">
    <header
      class="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-slate-700/60 bg-panel-700/60 px-4 py-2.5"
    >
      <h2 class="flex items-center gap-1.5 font-mono text-xs uppercase tracking-[0.2em] text-slate-300">
        {{ map?.label ?? 'Valle' }} · medida avanzada
        <HintTip tip="mapa.banda" placement="bottom" />
      </h2>

      <!-- Un servicio cada vez. Tres redes encima del mismo valle no se leen. -->
      <div class="inline-flex rounded border border-slate-700 p-0.5">
        <button
          v-for="d in ORDER"
          :key="d"
          type="button"
          :aria-pressed="domain === d"
          class="rounded px-3 py-1 font-mono text-[10px] uppercase tracking-wider transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
          :class="domain === d ? 'bg-signal-data/15 text-signal-data' : 'text-slate-500 hover:text-slate-300'"
          @click="domain = d"
        >
          {{ DOMAIN_LABELS[d] }}
        </button>
      </div>
    </header>

    <div v-if="!map || !frame" class="flex-1 p-8 text-center font-mono text-sm text-slate-600">
      Sin acometidas todavía. Comunicaciones tiene que enrutarlas.
    </div>

    <div v-else class="flex min-h-0 flex-1 flex-col lg:flex-row">
      <!-- 1. La hoja de ruta. Peor primero: es el orden en que se recorre. -->
      <aside
        class="shrink-0 overflow-y-auto border-slate-700/60 lg:w-56 lg:border-r"
        aria-label="Hoja de ruta"
      >
        <p class="ind-label sticky top-0 z-10 border-b border-slate-800 bg-panel-800 px-3 py-2">
          Hoja de ruta
        </p>
        <p v-if="!rows.length" class="px-3 py-4 font-mono text-[11px] text-slate-600">
          Todavía no hay consumo que repartir.
        </p>
        <ol v-else class="divide-y divide-slate-800">
          <li v-for="(row, i) in rows" :key="row.barrio">
            <button
              type="button"
              class="flex w-full items-baseline gap-2 px-3 py-2 text-left transition-colors hover:bg-panel-700/40 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
              :class="selectedBarrio === row.barrio ? 'bg-panel-700/60' : ''"
              @click="pickBarrio(row.barrio)"
            >
              <span class="w-4 shrink-0 font-mono text-[10px] tabular-nums text-slate-600">
                {{ i + 1 }}
              </span>
              <span class="min-w-0 flex-1">
                <span class="block truncate font-mono text-[12px] text-slate-200">
                  {{ row.label }}
                </span>
                <span class="ind-label normal-case tracking-normal">
                  {{ row.meters }} acometida{{ row.meters === 1 ? '' : 's' }} ·
                  {{ row.authorized }} con alta
                </span>
              </span>
              <span
                class="shrink-0 font-mono text-[13px] tabular-nums"
                :class="lossVerdict(row.index).tone"
              >
                {{ row.index.toFixed(0) }}%
              </span>
            </button>
          </li>
        </ol>
      </aside>

      <!-- 2. El mapa. -->
      <div class="min-h-0 flex-1 overflow-auto bg-mapa-fondo p-3">
        <svg
          :viewBox="`0 0 ${box.width} ${box.height}`"
          preserveAspectRatio="xMidYMid meet"
          class="mx-auto h-full max-h-[75vh] w-auto max-w-full"
          role="img"
          :aria-label="`Reparto de ${DOMAIN_LABELS[domain]} en el ${map.label}`"
        >
          <!-- El fondo del valle. Una sola banda de ladera: a esta escala
               la orografía no da para más y tampoco hace falta. -->
          <path :d="ringPath(map.ridge)" class="fill-mapa-ladera" />
          <path :d="ringPath(map.floor)" class="fill-mapa-valle" />

          <!-- Las vainas, todas primero, para que ningún núcleo quede tapado
               por la banda del barrio siguiente. -->
          <g fill="none" stroke-linecap="round">
            <path
              v-for="row in rows"
              :key="`v-${row.barrio}`"
              class="banda"
              :class="[
                sheathClass(row),
                selectedBarrio && selectedBarrio !== row.barrio ? 'opacity-15' : 'opacity-60',
              ]"
              :d="path(row)"
              :stroke-width="bandWidth(row)"
            />
          </g>
          <g fill="none" stroke-linecap="round">
            <path
              v-for="row in rows"
              :key="`n-${row.barrio}`"
              class="banda stroke-balance-medido"
              :class="selectedBarrio && selectedBarrio !== row.barrio ? 'opacity-25' : ''"
              :d="path(row)"
              :stroke-width="coreWidth(row)"
            />
          </g>

          <!-- El río. Es la única línea con color propio y hace de norte: con
               él puesto, una rosa de los vientos sobra. -->
          <path
            :d="linePath(map.river)"
            class="stroke-mapa-rio"
            fill="none"
            stroke-width="3.5"
            stroke-linecap="round"
          />
          <text
            v-if="riverAnchor"
            :x="riverAnchor.x - 8"
            :y="riverAnchor.y"
            text-anchor="end"
            class="rotulo fill-mapa-rio font-mono text-[15px] italic"
          >
            {{ map.river_label }}
          </text>

          <!-- Las plantas. Sin color: en esta pantalla nunca son lo anormal. -->
          <g v-if="site && sitePoint">
            <rect
              :x="sitePoint.x - 7"
              :y="sitePoint.y - 7"
              width="14"
              height="14"
              class="fill-mapa-hito"
              :transform="`rotate(45 ${sitePoint.x} ${sitePoint.y})`"
            />
            <text
              v-if="siteLabel"
              :x="siteLabel.x"
              :y="siteLabel.y"
              :text-anchor="siteLabel.anchor"
              class="rotulo fill-slate-400 font-mono text-[14px] uppercase tracking-[0.18em]"
            >
              {{ site.label }}
            </text>
          </g>

          <!-- Las acometidas. -->
          <g>
            <g
              v-for="meter in meters"
              :key="meter.niu"
              class="cursor-pointer"
              role="button"
              tabindex="0"
              :aria-label="`${meter.display_name}, ${MARK_WORD[markOf(meter)]}, ${meter.barrio_label}`"
              @click="pick(meter)"
              @keydown.enter.prevent="pick(meter)"
              @keydown.space.prevent="pick(meter)"
            >
              <title>
                {{ meter.display_name }} · {{ MARK_WORD[markOf(meter)] }} · {{ meter.barrio_label }}
              </title>
              <!-- El aro señala al jugador: quién hay detrás de un medidor
                   cambia la conversación, y da igual el estado en que esté. -->
              <circle
                v-if="!meter.is_bot"
                :cx="at(meter).x"
                :cy="at(meter).y"
                r="9"
                fill="none"
                class="stroke-signal-data/70"
                stroke-width="1.2"
              />
              <rect
                class="marca"
                :class="MARK_CLASS[markOf(meter)]"
                :x="at(meter).x - 5"
                :y="at(meter).y - 5"
                width="10"
                height="10"
                stroke-width="2"
                :stroke-dasharray="markOf(meter) === 'pending' ? '3 2' : undefined"
              />
              <rect
                v-if="selectedNiu === meter.niu"
                :x="at(meter).x - 11"
                :y="at(meter).y - 11"
                width="22"
                height="22"
                fill="none"
                class="stroke-slate-100"
                stroke-width="1.5"
              />
            </g>
          </g>

          <!-- Topónimos. Versalitas espaciadas: la diferencia con los datos
               la marca el estilo, no una familia nueva.
               Van los últimos, encima de las marcas, como en cualquier plano
               impreso: un nombre tapado a medias no se lee y uno que se lee
               tapa como mucho media marca, que sigue diciendo su color y su
               forma. No interceptan el ratón, así que el medidor de debajo
               se puede seguir eligiendo. -->
          <text
            v-for="name in labels"
            :key="`t-${name.key}`"
            :x="name.x"
            :y="name.y"
            :text-anchor="name.anchor"
            class="rotulo pointer-events-none fill-slate-500 font-mono text-[13px] uppercase tracking-[0.28em]"
            :class="selectedBarrio && selectedBarrio !== name.key ? 'opacity-30' : ''"
          >
            {{ name.text }}
          </text>

          <!-- Escala gráfica. Una fuga a dos kilómetros de otra no es la
               misma cuadrilla, y sin escala eso no se puede estimar. -->
          <g :transform="`translate(24 ${box.height - 26})`">
            <line x1="0" y1="0" :x2="bar.px" y2="0" class="stroke-mapa-malla" stroke-width="3" />
            <line x1="0" y1="-5" x2="0" y2="5" class="stroke-mapa-malla" stroke-width="3" />
            <line :x1="bar.px" y1="-5" :x2="bar.px" y2="5" class="stroke-mapa-malla" stroke-width="3" />
            <text :x="bar.px + 10" y="5" class="fill-slate-600 font-mono text-[14px]">
              {{ bar.km }} km
            </text>
          </g>
        </svg>
      </div>

      <!-- 3. La ficha. Nunca vacía: si no hay nada elegido, explica el mapa. -->
      <aside
        class="shrink-0 overflow-y-auto border-slate-700/60 lg:w-72 lg:border-l"
        aria-live="polite"
      >
        <!-- Una acometida -->
        <div v-if="selectedMeter" class="p-3">
          <p class="ind-label">Acometida</p>
          <p class="mt-1 font-mono text-[15px] text-slate-100">
            {{ selectedMeter.display_name }}
          </p>
          <p class="font-mono text-[11px] text-slate-500">
            NIU {{ selectedMeter.niu }} · {{ selectedMeter.premises_label }}
          </p>
          <p class="mt-0.5 font-mono text-[11px] uppercase tracking-[0.18em] text-slate-500">
            {{ selectedMeter.barrio_label }}
          </p>

          <p
            class="mt-3 inline-block rounded border px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wider"
            :class="{
              'border-signal-ok/40 bg-signal-ok/10 text-signal-ok': markOf(selectedMeter) === 'authorized',
              'border-signal-warn/40 bg-signal-warn/10 text-signal-warn': markOf(selectedMeter) === 'pending',
              'border-signal-alert/40 bg-signal-alert/10 text-signal-alert': markOf(selectedMeter) === 'rejected',
              'border-balance-mudo/60 bg-balance-mudo/10 text-balance-mudo': markOf(selectedMeter) === 'unread',
            }"
          >
            {{ MARK_WORD[markOf(selectedMeter)] }}
          </p>

          <!-- El alta se resuelve aquí mismo: el sitio donde apareció el
               punto es el sitio donde se decide qué hacer con él. -->
          <div v-if="selectedMeter.state === 'pending'" class="mt-3 flex gap-2">
            <button
              type="button"
              class="flex-1 rounded border border-signal-ok/60 bg-signal-ok/15 px-2 py-1.5 font-mono text-[10px] uppercase tracking-wider text-signal-ok transition-colors hover:bg-signal-ok/25 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
              @click="emit('authorize', selectedMeter.niu, true)"
            >
              Autorizar
            </button>
            <button
              type="button"
              class="flex-1 rounded border border-slate-600 px-2 py-1.5 font-mono text-[10px] uppercase tracking-wider text-slate-400 transition-colors hover:border-signal-alert/60 hover:text-signal-alert focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
              title="No corta el servicio: deja el consumo sin medir"
              @click="emit('authorize', selectedMeter.niu, false)"
            >
              Rechazar
            </button>
          </div>

          <dl class="mt-3 space-y-1 border-t border-slate-800 pt-2">
            <div v-for="d in ORDER" :key="d" class="flex items-baseline gap-2 text-[11px]">
              <dt class="text-slate-500">{{ DOMAIN_LABELS[d] }}</dt>
              <dd class="ml-auto font-mono tabular-nums text-slate-200">
                {{ demandOf(selectedMeter, d)?.instant.toFixed(2) ?? '—' }}
                <span class="text-slate-600">{{ demandOf(selectedMeter, d)?.unit }}</span>
              </dd>
            </div>
          </dl>
          <p class="mt-2 font-mono text-[10px] leading-relaxed text-slate-600">
            {{ METER_STATE_LABELS[selectedMeter.state] }} ·
            {{ selectedMeter.is_bot ? 'automata' : 'jugador' }}
          </p>
        </div>

        <!-- Un barrio -->
        <div v-else-if="selectedRows.length" class="p-3">
          <p class="ind-label">Barrio</p>
          <p class="mt-1 font-mono text-[15px] text-slate-100">{{ selectedRows[0]!.label }}</p>
          <div v-for="row in selectedRows" :key="row.domain" class="mt-3 border-t border-slate-800 pt-2">
            <div class="flex items-baseline justify-between">
              <p class="font-mono text-[11px] uppercase tracking-wider text-slate-400">
                {{ DOMAIN_LABELS[row.domain] }}
              </p>
              <p class="font-mono text-[11px]" :class="lossVerdict(row.index).tone">
                {{ row.index.toFixed(1) }} % · {{ lossVerdict(row.index).word }}
              </p>
            </div>
            <dl class="mt-1 space-y-0.5">
              <div class="flex items-center gap-2 text-[11px]">
                <span class="h-2 w-2 shrink-0 rounded-sm bg-balance-medido"></span>
                <dt class="text-slate-400">Medido</dt>
                <dd class="ml-auto font-mono tabular-nums text-slate-200">
                  {{ row.measured.toFixed(2) }} {{ row.unit }}
                </dd>
              </div>
              <div class="flex items-center gap-2 text-[11px]">
                <span class="h-2 w-2 shrink-0 rounded-sm bg-balance-hurtado"></span>
                <dt class="text-slate-400">Sin medida</dt>
                <dd class="ml-auto font-mono tabular-nums text-slate-200">
                  {{ row.missing.toFixed(2) }} {{ row.unit }}
                </dd>
              </div>
              <div class="flex items-center gap-2 text-[11px]">
                <span class="h-2 w-2 shrink-0 rounded-sm bg-balance-mudo"></span>
                <dt class="text-slate-400">Sin leer</dt>
                <dd class="ml-auto font-mono tabular-nums text-slate-200">
                  {{ row.unread.toFixed(2) }} {{ row.unit }}
                </dd>
              </div>
            </dl>
            <p class="mt-1 font-mono text-[10px] text-slate-600">
              Entregado {{ row.delivered.toFixed(2) }} {{ row.unit }}
            </p>
          </div>
        </div>

        <!-- Nada elegido: la leyenda y la advertencia. -->
        <div v-else class="space-y-3 p-3">
          <div v-if="pending.length" class="rounded border border-signal-warn/50 bg-signal-warn/5 p-2.5">
            <p class="font-mono text-[10px] uppercase tracking-[0.2em] text-signal-warn">
              {{ pending.length }} alta{{ pending.length === 1 ? '' : 's' }} sin resolver
            </p>
            <p class="mt-1 font-mono text-[10px] leading-relaxed text-slate-500">
              Son los cuadros huecos del mapa. Mientras esperan, su consumo entero
              está en la vaina roja de su barrio.
            </p>
          </div>

          <div>
            <p class="ind-label">Cómo se lee</p>
            <dl class="mt-1.5 space-y-1.5 font-mono text-[10px] leading-relaxed text-slate-500">
              <div class="flex gap-2">
                <span class="mt-1 h-2 w-6 shrink-0 rounded-sm bg-balance-medido"></span>
                <dd>El núcleo macizo de cada banda: lo que se midió.</dd>
              </div>
              <div class="flex gap-2">
                <span class="mt-1 h-2 w-6 shrink-0 rounded-sm bg-balance-hurtado/60"></span>
                <dd>La vaina: lo que se entregó y nadie contó. Ahí va la cuadrilla.</dd>
              </div>
              <div class="flex gap-2">
                <span class="mt-1 h-2 w-6 shrink-0 rounded-sm bg-balance-mudo/60"></span>
                <dd>Vaina ocre: manda el medidor que dejó de publicar. Eso es antena, no visita.</dd>
              </div>
            </dl>
            <dl class="mt-2 space-y-1.5 font-mono text-[10px] leading-relaxed text-slate-500">
              <div class="flex items-center gap-2">
                <span class="h-2.5 w-2.5 shrink-0 bg-balance-medido"></span>
                <dd>Acometida medida</dd>
              </div>
              <div class="flex items-center gap-2">
                <span class="h-2.5 w-2.5 shrink-0 border-2 border-dashed border-signal-warn"></span>
                <dd>Pendiente de alta</dd>
              </div>
              <div class="flex items-center gap-2">
                <span class="h-2.5 w-2.5 shrink-0 border-2 border-balance-mudo"></span>
                <dd>Sin leer</dd>
              </div>
              <div class="flex items-center gap-2">
                <span class="h-2.5 w-2.5 shrink-0 bg-balance-hurtado"></span>
                <dd>Sin medida</dd>
              </div>
              <div class="flex items-center gap-2">
                <span class="h-2.5 w-2.5 shrink-0 rounded-full border border-signal-data/70"></span>
                <dd>Con jugador detrás</dd>
              </div>
            </dl>
          </div>

          <p class="border-t border-slate-800 pt-2 font-mono text-[10px] leading-relaxed text-slate-600">
            {{ map.note }}
          </p>
        </div>
      </aside>
    </div>
  </section>
</template>

<style scoped>
/*
 * Realce de rótulo: la letra lleva por debajo un trazo del color del fondo
 * del mapa. Es lo que hace cualquier plano impreso para que un topónimo se
 * lea encima de una carretera, y aquí lo que hay debajo son las bandas de
 * reparto, que es lo más brillante de la pantalla. Sin esto, media docena
 * de nombres quedan ilegibles justo en el eje del valle.
 *
 * El color va escrito porque un `stroke` no sale de una utilidad de Tailwind
 * combinado con `paint-order`; es el mismo de `mapa.fondo`.
 */
.rotulo {
  paint-order: stroke;
  stroke: #090d11;
  stroke-width: 3px;
  stroke-linejoin: round;
}

/*
 * El único momento con movimiento de esta pantalla: al resolverse un alta,
 * el núcleo de la banda de ese barrio se ensancha hasta comerse la vaina.
 * Es el aterrizaje del medidor, y dura lo que dura mirar hacia allí.
 */
.banda {
  transition: stroke-width 600ms cubic-bezier(0.4, 0, 0.2, 1);
}

.marca {
  transition: fill 400ms ease, stroke 400ms ease;
}

@media (prefers-reduced-motion: reduce) {
  .banda,
  .marca {
    transition: none;
  }
}
</style>
