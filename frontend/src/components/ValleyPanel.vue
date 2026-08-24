<script setup lang="ts">
/**
 * El valle: dónde está lo que no se puede medir.
 *
 * El panel de medida avanzada ya contesta **cuánto** se pierde. Esta
 * pantalla contesta la otra mitad de la pregunta, que es la que mueve a
 * alguien de la silla: **a dónde mando la cuadrilla**. Por eso no es un
 * mapa con chinchetas sino una hoja de ruta — la lista va de peor a mejor y
 * el mapa es la explicación de por qué.
 *
 * En un monitor las tres piezas son columnas, como en una sala de control:
 * ruta, mapa y ficha. En vertical el mapa va arriba a todo el ancho, la
 * ruta debajo y la ficha sube desde el borde inferior. El detalle está en
 * el marcado, con una sola copia de cada pieza.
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
 * el tercer número lo dice la ficha, con palabras.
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
import { computed, onBeforeUnmount, ref, watch } from 'vue'

import HintTip from './HintTip.vue'
import { useCoarsePointer } from '../composables/usePointerMode'
import type { AmiFrame, BarrioBalance, Domain, MeterView, ValleyMap } from '../contracts'
import { DOMAIN_LABELS, METER_STATE_LABELS, lossVerdict } from '../lib/labels'
import { canvas, polyline, projector, ribbon, ring, riverSide, scaleBar } from '../lib/valle'

const props = defineProps<{
  map: ValleyMap | null
  /**
   * Por qué el plano no llegó. Es otra pantalla, no la de «sin datos», y
   * lleva el motivo escrito: quien la mira suele estar en otro dispositivo
   * y lo único que puede contar es lo que ponga aquí.
   */
  error?: string | null
  frame: AmiFrame | null
}>()
const emit = defineEmits<{
  (e: 'authorize', niu: string, allow: boolean): void
  (e: 'reload'): void
}>()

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

/**
 * Con el dedo no se elige un punto: se elige un barrio.
 *
 * El mapa mide mil unidades de ancho y se dibuja en trescientos y pico
 * pixeles, asi que una acometida ocupa tres pixeles. Un blanco de dedo
 * decente serian ciento veinte unidades — mas que el radio del barrio
 * entero, y las marcas se comerian unas a otras. La respuesta no es
 * agrandar el punto hasta que mienta: es que en un movil el camino
 * principal sea la tira de barrios de abajo, y que al abrir un barrio
 * salgan sus acometidas en lista. El punto sigue siendo pulsable para
 * quien pueda; deja de ser la unica forma de llegar.
 */
const coarse = useCoarsePointer()

/** Lado de la marca y de su blanco, en píxeles de pantalla. */
const MARK_PX = 9
const HIT_PX = computed(() => (coarse.value ? 34 : 20))

/** La leyenda, que en escritorio vive siempre a la derecha. */
const legendOpen = ref(false)

const WIDTH = 1000

/**
 * Cuántas unidades del plano mide un píxel de pantalla.
 *
 * Un SVG con `viewBox` encoge todo por igual, rótulos incluidos. En un
 * monitor eso daba topónimos de trece píxeles; en un móvil, de cuatro —
 * ilegibles, que es tanto como no dibujarlos. Aquí se mide el ancho de
 * verdad y los tamaños se piden en píxeles reales, así que la letra mide lo
 * mismo en las dos pantallas y lo que cambia es cuánto plano cabe detrás.
 * Que es exactamente lo que hace un mapa al alejarse.
 *
 * Se mide el SVG y no el hueco que lo contiene. No es lo mismo: el plano es
 * alto y estrecho, así que en un monitor ancho se queda limitado por la
 * altura y sobra medio hueco a los lados. Midiendo el hueco, la letra salía
 * a la mitad de lo pedido justo en la pantalla donde más plano hay.
 */
const frame = ref<SVGSVGElement | null>(null)
const rendered = ref(0)
let observer: ResizeObserver | null = null

/**
 * Se vigila la aparición del SVG, no el montaje del componente.
 *
 * Y esa diferencia era el fallo: el `<svg>` cuelga del `v-else`, así que
 * mientras el plano no ha llegado NO EXISTE. Al montar, un `observe()` no
 * tiene a qué agarrarse; cuando el plano llega y el elemento aparece, ya no
 * hay nadie mirando. `rendered` se quedaba en cero, `k` en uno, y el mapa se
 * dibujaba entero a un tercio de escala: hilos de medio píxel y rótulos de
 * tres. Está todo ahí y no se ve nada, que es la peor forma de fallar.
 *
 * En un monitor no se notaba porque el plano ya estaba pedido antes de abrir
 * la pestaña, así que al montar el SVG existía. En un móvil, abrir la
 * pestaña era lo que disparaba la petición.
 */
watch(
  frame,
  (svg) => {
    observer?.disconnect()
    observer = null
    // Sin `ResizeObserver` se dibuja igual, con la letra pequeña. Una
    // excepción aquí sería ninguna pantalla, que es peor.
    if (!svg || typeof ResizeObserver === 'undefined') return
    observer = new ResizeObserver((entries) => {
      const entry = entries[0]
      if (entry) rendered.value = entry.contentRect.width
    })
    observer.observe(svg)
  },
  { immediate: true, flush: 'post' },
)

onBeforeUnmount(() => {
  observer?.disconnect()
  observer = null
})

/** Unidades del plano por píxel. Uno mientras no se haya medido nada. */
const k = computed(() => (rendered.value > 0 ? WIDTH / rendered.value : 1))

/** Pantalla estrecha de verdad: no cabe el callejero entero rotulado. */
const narrow = computed(() => rendered.value > 0 && rendered.value < 520)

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

/** Las acometidas del barrio abierto, para llegar a una sin apuntar al punto. */
const barrioMeters = computed(() =>
  selectedBarrio.value ? meters.value.filter((m) => m.barrio === selectedBarrio.value) : [],
)

/**
 * Si la hoja inferior tiene algo que decir.
 *
 * En escritorio la columna derecha nunca esta vacia —sin nada elegido
 * explica el mapa—, pero en un movil una leyenda permanente se comeria
 * media pantalla del mapa que explica. Ahi sube solo cuando hay algo que
 * mirar, y la leyenda se pide.
 */
const sheetOpen = computed(
  () => selectedMeter.value !== null || selectedRows.value.length > 0 || legendOpen.value,
)

function closeSheet(): void {
  selectedNiu.value = null
  selectedBarrio.value = null
  legendOpen.value = false
}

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
const LABEL_GAP_PX = 15

/** Cuántos barrios se rotulan cuando la pantalla no da para los diecisiete. */
const NARROW_LABELS = 5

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
  // En un móvil no caben diecisiete nombres a tamaño legible. Se rotulan los
  // peores de la hoja de ruta y el que esté abierto; los demás siguen ahí,
  // como punto, y la tira de abajo los nombra. Es lo que hace cualquier mapa
  // al alejarse: deja de rotular lo que no cabe en vez de encoger la letra
  // hasta que no se lea ninguno.
  const visible = narrow.value
    ? rows.value.filter((row, i) => i < NARROW_LABELS || row.barrio === selectedBarrio.value)
    : rows.value
  const items = visible.map((row) => {
    const p = to(row.location)
    const side = riverSide(row.location, river)
    return {
      key: row.barrio,
      text: row.label,
      side,
      x: p.x + side * 13 * k.value,
      y: p.y + 4 * k.value,
      anchor: side < 0 ? ('end' as const) : ('start' as const),
    }
  })
  for (const side of [-1, 1]) {
    const column = items.filter((i) => i.side === side).sort((a, b) => a.y - b.y)
    for (let i = 1; i < column.length; i += 1) {
      const previous = column[i - 1]
      const current = column[i]
      const gap = LABEL_GAP_PX * k.value
      if (previous && current && current.y - previous.y < gap) {
        current.y = previous.y + gap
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
  return {
    x: p.x + (inward ? -16 : 16) * k.value,
    y: p.y + 5 * k.value,
    anchor: inward ? 'end' : 'start',
  } as const
})

function pick(meter: MeterView): void {
  selectedNiu.value = selectedNiu.value === meter.niu ? null : meter.niu
  selectedBarrio.value = selectedNiu.value ? meter.barrio : null
}

function pickBarrio(key: string): void {
  selectedBarrio.value = selectedBarrio.value === key ? null : key
  selectedNiu.value = null
  legendOpen.value = false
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

      <div class="flex items-center gap-2">
        <!-- La leyenda es permanente en escritorio y a peticion en el movil:
             ahi ocuparia media pantalla del mapa que viene a explicar. -->
        <button
          type="button"
          class="rounded border border-slate-700 px-2 py-1 font-mono text-[10px] uppercase tracking-wider text-slate-500 transition-colors hover:text-slate-300 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data lg:hidden"
          @click="legendOpen = !legendOpen"
        >
          Leyenda
        </button>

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
      </div>
    </header>

    <!--
      Tres razones distintas para no poder dibujar, y tres mensajes. El de
      antes decía «sin acometidas» pasara lo que pasara, así que cuando el
      que faltaba era el plano mandaba a buscar el problema al sitio
      equivocado: a comunicaciones, que no tenía nada que ver.
    -->
    <div v-if="error && !map" class="flex-1 space-y-3 p-8 text-center">
      <p class="font-mono text-sm text-signal-warn">No se pudo cargar el plano del valle.</p>
      <p class="font-mono text-[11px] text-slate-500">
        Las acometidas están; lo que falta es el dibujo sobre el que van.
      </p>
      <p class="font-mono text-[10px] text-slate-600">{{ error }}</p>
      <button
        type="button"
        class="rounded border border-slate-600 px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-slate-300 transition-colors hover:border-signal-data/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
        @click="emit('reload')"
      >
        Reintentar
      </button>
    </div>

    <div v-else-if="!map" class="flex-1 p-8 text-center font-mono text-sm text-slate-600">
      Cargando el plano del valle…
    </div>

    <div v-else-if="!frame" class="flex-1 p-8 text-center font-mono text-sm text-slate-600">
      Sin acometidas todavía. Comunicaciones tiene que enrutarlas.
    </div>

    <!--
      En escritorio son tres columnas de sala de control: ruta, mapa y ficha.
      En un móvil eso apilaba diecisiete filas de lista ENCIMA del mapa, que
      es lo que se ha venido a ver.

      En vertical se invierte el orden: el mapa primero, con el ancho entero
      —el valle es alto y estrecho, que es la forma de un teléfono—, y la
      ruta debajo, quedándose con la altura que al mapa le sobra. La ficha
      sube desde abajo solo cuando hay algo elegido.

      La ruta sigue siendo una lista vertical y no una tira que se arrastra
      de lado: al mapa le sobraba altura, no ancho, y un carrusel horizontal
      esconde justo lo que hay que comparar de un vistazo.
    -->
    <div v-else class="relative flex min-h-0 flex-1 flex-col lg:flex-row">
      <!-- 1. La hoja de ruta. Peor primero: es el orden en que se recorre. -->
      <aside
        class="order-2 flex min-h-0 flex-1 flex-col overflow-hidden border-t border-slate-700/60 lg:order-1 lg:w-56 lg:flex-none lg:border-r lg:border-t-0"
        aria-label="Hoja de ruta"
      >
        <p class="ind-label shrink-0 border-b border-slate-800 bg-panel-800 px-3 py-2">
          Hoja de ruta
        </p>
        <p v-if="!rows.length" class="px-3 py-4 font-mono text-[11px] text-slate-600">
          Todavía no hay consumo que repartir.
        </p>
        <ol v-else class="min-h-0 flex-1 divide-y divide-slate-800 overflow-y-auto">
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
                <!-- Razon y no dos cifras sueltas: lo que se compara de un
                     vistazo entre barrios es cuantas faltan por dar de alta. -->
                <span class="ind-label block truncate normal-case tracking-normal">
                  {{ row.authorized }}/{{ row.meters }} con alta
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

      <!-- 2. El mapa. En vertical se lleva la mayor parte de la ventana: el
           valle es alto y estrecho, que es justo la forma de un movil. -->
      <div
        class="order-1 flex shrink-0 items-center justify-center overflow-hidden bg-mapa-fondo p-3 lg:order-2 lg:min-h-0 lg:flex-1"
      >
        <!--
          La proporción va escrita y no se deja al tamaño intrínseco del
          `viewBox`: hay navegadores que con `width:100%` y sin alto le dan
          al SVG una altura de catálogo, o ninguna. Escrita, el hueco sale
          siempre de las mismas dos cifras que el plano.
        -->
        <svg
          ref="frame"
          :style="{ aspectRatio: `${box.width} / ${box.height}` }"
          :viewBox="`0 0 ${box.width} ${box.height}`"
          preserveAspectRatio="xMidYMid meet"
          class="w-full lg:h-full lg:max-h-full lg:w-auto lg:max-w-full"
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
            :stroke-width="3 * k"
            stroke-linecap="round"
          />
          <text
            v-if="riverAnchor"
            :x="riverAnchor.x - 8 * k"
            :y="riverAnchor.y"
            text-anchor="end"
            class="rotulo fill-mapa-rio font-mono italic"
            :font-size="13 * k"
            :stroke-width="3 * k"
          >
            {{ map.river_label }}
          </text>

          <!-- Las plantas. Sin color: en esta pantalla nunca son lo anormal. -->
          <g v-if="site && sitePoint">
            <rect
              :x="sitePoint.x - 6 * k"
              :y="sitePoint.y - 6 * k"
              :width="12 * k"
              :height="12 * k"
              class="fill-mapa-hito"
              :transform="`rotate(45 ${sitePoint.x} ${sitePoint.y})`"
            />
            <text
              v-if="siteLabel"
              :x="siteLabel.x"
              :y="siteLabel.y"
              :text-anchor="siteLabel.anchor"
              class="rotulo fill-slate-400 font-mono uppercase tracking-[0.18em]"
              :font-size="12 * k"
              :stroke-width="3 * k"
            >
              {{ narrow ? site.short : site.label }}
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
              <!-- Blanco invisible: la marca mide diez unidades y con el dedo
                   eso es un pixel y medio. Engorda con el puntero grueso, no
                   con el ancho de pantalla — el que apunta es el dedo. -->
              <rect
                :x="at(meter).x - (HIT_PX * k) / 2"
                :y="at(meter).y - (HIT_PX * k) / 2"
                :width="HIT_PX * k"
                :height="HIT_PX * k"
                fill="transparent"
              />
              <!-- El aro señala al jugador: quién hay detrás de un medidor
                   cambia la conversación, y da igual el estado en que esté. -->
              <circle
                v-if="!meter.is_bot"
                :cx="at(meter).x"
                :cy="at(meter).y"
                :r="MARK_PX * 0.9 * k"
                fill="none"
                class="stroke-signal-data/70"
                :stroke-width="1.2 * k"
              />
              <rect
                class="marca"
                :class="MARK_CLASS[markOf(meter)]"
                :x="at(meter).x - (MARK_PX * k) / 2"
                :y="at(meter).y - (MARK_PX * k) / 2"
                :width="MARK_PX * k"
                :height="MARK_PX * k"
                :stroke-width="2 * k"
                :stroke-dasharray="markOf(meter) === 'pending' ? `${3 * k} ${2 * k}` : undefined"
              />
              <rect
                v-if="selectedNiu === meter.niu"
                :x="at(meter).x - MARK_PX * 1.1 * k"
                :y="at(meter).y - MARK_PX * 1.1 * k"
                :width="MARK_PX * 2.2 * k"
                :height="MARK_PX * 2.2 * k"
                fill="none"
                class="stroke-slate-100"
                :stroke-width="1.5 * k"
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
            class="rotulo pointer-events-none fill-slate-500 font-mono uppercase tracking-[0.28em]"
            :class="selectedBarrio && selectedBarrio !== name.key ? 'opacity-30' : ''"
            :font-size="11 * k"
            :stroke-width="3 * k"
          >
            {{ name.text }}
          </text>

          <!-- Escala gráfica. Una fuga a dos kilómetros de otra no es la
               misma cuadrilla, y sin escala eso no se puede estimar. -->
          <g :transform="`translate(${20 * k} ${box.height - 22 * k})`">
            <line x1="0" y1="0" :x2="bar.px" y2="0" class="stroke-mapa-malla" :stroke-width="3 * k" />
            <line x1="0" :y1="-4 * k" x2="0" :y2="4 * k" class="stroke-mapa-malla" :stroke-width="3 * k" />
            <line
              :x1="bar.px"
              :y1="-4 * k"
              :x2="bar.px"
              :y2="4 * k"
              class="stroke-mapa-malla"
              :stroke-width="3 * k"
            />
            <text
              :x="bar.px + 8 * k"
              :y="4 * k"
              class="fill-slate-600 font-mono"
              :font-size="11 * k"
            >
              {{ bar.km }} km
            </text>
          </g>
        </svg>
      </div>

      <!--
        3. La ficha. En escritorio es la tercera columna y nunca está vacía:
        sin nada elegido explica el mapa. En un móvil es la misma pieza con
        otra posición — una hoja que sube desde abajo cuando hay algo que
        mirar. Un solo bloque de marcado, dos colocaciones: dos copias se
        acabarían contando cosas distintas.

        Va anclada a la ventana y no al panel: en vertical el panel es más
        alto que la pantalla —la hoja de ruta se extiende hacia abajo— y una
        ficha pegada a su borde inferior aparecería fuera de la vista, que es
        el único sitio donde no sirve para nada.
      -->
      <aside
        class="fixed inset-x-0 bottom-0 z-30 order-3 max-h-[60svh] overflow-y-auto border-t border-slate-700/60 bg-panel-800/95 pb-[env(safe-area-inset-bottom)] backdrop-blur-sm lg:static lg:z-0 lg:max-h-none lg:w-72 lg:shrink-0 lg:border-l lg:border-t-0 lg:bg-transparent lg:pb-0 lg:backdrop-blur-none"
        :class="sheetOpen ? '' : 'hidden lg:block'"
        aria-live="polite"
      >
        <!-- Cerrar solo existe donde la ficha tapa algo. -->
        <div class="sticky top-0 flex justify-end bg-panel-800/95 px-3 pt-2 lg:hidden">
          <button
            type="button"
            class="rounded border border-slate-700 px-2 py-1 font-mono text-[10px] uppercase tracking-wider text-slate-400 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
            @click="closeSheet"
          >
            Cerrar
          </button>
        </div>
        <!-- Una acometida -->
        <div v-if="selectedMeter" class="p-3">
          <!-- Vuelta al barrio: se llega a una acometida por su barrio, así
               que el camino de vuelta tiene que existir. -->
          <button
            v-if="selectedBarrio"
            type="button"
            class="ind-label mb-1 flex items-center gap-1 transition-colors hover:text-slate-300 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
            @click="selectedNiu = null"
          >
            ← {{ selectedMeter.barrio_label }}
          </button>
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

          <!-- Las acometidas del barrio. Es el camino a una de ellas cuando
               apuntar a un punto de tres píxeles no es realista. -->
          <div v-if="barrioMeters.length" class="mt-3 border-t border-slate-800 pt-2">
            <p class="ind-label">Acometidas</p>
            <ul class="mt-1 divide-y divide-slate-800">
              <li v-for="meter in barrioMeters" :key="meter.niu">
                <button
                  type="button"
                  class="flex w-full items-center gap-2 py-1.5 text-left transition-colors hover:text-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
                  @click="selectedNiu = meter.niu"
                >
                  <span
                    class="h-2.5 w-2.5 shrink-0 border-2"
                    :class="{
                      'border-balance-medido bg-balance-medido': markOf(meter) === 'authorized',
                      'border-dashed border-signal-warn': markOf(meter) === 'pending',
                      'border-balance-mudo': markOf(meter) === 'unread',
                      'border-balance-hurtado bg-balance-hurtado': markOf(meter) === 'rejected',
                    }"
                  ></span>
                  <span class="min-w-0 flex-1 truncate font-mono text-[12px] text-slate-300">
                    {{ meter.display_name }}
                  </span>
                  <span class="shrink-0 font-mono text-[9px] uppercase tracking-wider text-slate-500">
                    {{ MARK_WORD[markOf(meter)] }}
                  </span>
                </button>
              </li>
            </ul>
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
 * combinado con `paint-order`; es el mismo de `mapa.fondo`. El grosor lo pone
 * la plantilla, que es la que sabe a qué escala se está dibujando.
 */
.rotulo {
  paint-order: stroke;
  stroke: #090d11;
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
