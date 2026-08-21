<script setup lang="ts">
/**
 * El P&ID vivo: el plano del proceso con sus lecturas en su sitio.
 *
 * Por qué está casi todo en gris
 * ------------------------------
 * Es deliberado, y es lo contrario de lo que se dibujaría por instinto. Un
 * sinóptico decorado —bomba verde, tubería azul, válvula roja— no tiene
 * dónde poner una alarma: si todo lleva color, el color no significa nada.
 * La doctrina de HMI de alto rendimiento (ISA-101) invierte la regla: el
 * proceso se dibuja en grises de bajo contraste y **el color se reserva
 * para lo anormal**. Una pantalla que parece sosa cuando todo va bien es
 * una pantalla en la que un ámbar se ve desde la puerta.
 *
 * El símbolo, por tanto, sigue diciendo su estado con el relleno: lleno es
 * en marcha o cerrado, hueco es parado o abierto. Es la convención de toda
 * la vida en un plano y sobrevive a una fotocopia en blanco y negro.
 *
 * El piloto de estado
 * -------------------
 * Encima de esa convención —y solo encima— va el piloto: un punto verde si
 * el equipo está en servicio, rojo si está parado, abierto o bloqueado, con
 * la palabra al lado. Va en el rótulo, no en el símbolo: el cuerpo del
 * equipo se queda gris para que un disparo siga siendo lo único rojo y
 * grande de la pantalla.
 *
 * La regleta bajo cada valor
 * --------------------------
 * Es la única tinta que se mueve. Muestra dónde cae la lectura dentro de su
 * escala, con muescas en los puntos de alarma. Contesta «¿cuánto me queda
 * hasta el disparo?», que es una pregunta que el número solo no contesta.
 */
import { computed, useId } from 'vue'

import {
  INK,
  TONE_INK,
  fitSize,
  readingFor,
  runWidth,
  type DiagramAlarm,
  type DiagramValue,
  type Pilot,
  type Reading,
} from '../lib/diagramReadings'
import type { DiagramInstrument, DiagramNode, NodeKind, ProcessDiagram } from '../lib/plantDiagrams'

interface Props {
  plan: ProcessDiagram
  values: DiagramValue[]
  alarms: DiagramAlarm[]
}

const props = defineProps<Props>()

const plan = computed(() => props.plan)
const byTag = computed(() => new Map(props.values.map((v) => [v.tag, v])))

/** Los recortes del nivel llevan id propio: puede haber dos planos en pantalla. */
const uid = useId()

/* --- Estado de la maquinaria discreta -------------------------------- */

/** ¿Está el equipo en servicio? `null` si no lo señaliza o no llega el dato. */
function running(node: DiagramNode): boolean | null {
  if (!node.state) return null
  const sample = byTag.value.get(node.state)
  if (!sample || sample.value === null) return null
  return sample.value >= 0.5
}

/** ¿Ha actuado el equipo de seguridad? `null` si no llega el dato. */
function tripped(node: DiagramNode): boolean | null {
  if (!node.trip) return null
  const sample = byTag.value.get(node.trip)
  if (!sample || sample.value === null) return null
  return sample.value >= 0.5
}

function nodeFill(node: DiagramNode): string {
  if (tripped(node) === true) return INK.tripped
  return running(node) === true ? INK.live : INK.fill
}

function nodeStroke(node: DiagramNode): string {
  return tripped(node) === true ? INK.alarm : INK.stroke
}

/** El piloto: color y palabra, o nada si el equipo no señaliza estado. */
function pilot(node: DiagramNode): Pilot | null {
  const trip = tripped(node)
  if (trip !== null) {
    return trip
      ? { ink: INK.alarm, word: node.on ?? 'DISPARADA' }
      : { ink: INK.on, word: node.off ?? 'EN SERVICIO' }
  }
  const run = running(node)
  if (run === null) return null
  return run
    ? { ink: INK.on, word: node.on ?? 'EN MARCHA' }
    : { ink: INK.off, word: node.off ?? 'PARADA' }
}

/** Llenado del depósito, 0–1, o null si no llega la medida. */
function levelOf(node: DiagramNode): number | null {
  if (!node.fill) return null
  const sample = byTag.value.get(node.fill)
  if (!sample || sample.value === null) return null
  const span = sample.maximum - sample.minimum || 1
  return Math.min(1, Math.max(0, (sample.value - sample.minimum) / span))
}

/* --- Rótulos del equipo ---------------------------------------------- *
 * Cada símbolo tiene su propio bulto, así que su rótulo se aparta lo que
 * haga falta. Un «DEPOSITO» escrito sobre la chapa del depósito no es un
 * rótulo, es una mancha.                                                 */
const LABEL_GAP: Partial<Record<NodeKind, [number, number]>> = {
  tank: [58, 56],
  heater: [36, 46],
  transformer: [34, 46],
  valve: [36, 42],
  regulator: [46, 42],
  filter: [32, 42],
  busbar: [14, 22],
  load: [24, 30],
  breaker: [26, 42],
  disconnector: [24, 40],
}

function labelY(node: DiagramNode): number {
  const [above, below] = LABEL_GAP[node.kind] ?? [30, 42]
  return node.labelAt === 'above' ? node.y - above : node.y + below
}

/* --- Instrumentos ---------------------------------------------------- */

/** La caja de lectura. 88 de ancho: «3120» y «m³/h» no caben en 76. */
const BOX_W = 88
const BOX_H = 30
const RAIL_X = 6
const RAIL_W = BOX_W - 12

/** Una lectura con la especificación del globo del que cuelga. */
type Instrument = Reading & { spec: DiagramInstrument }

const readings = computed<Instrument[]>(() =>
  plan.value.instruments.map((spec) => ({
    spec,
    ...readingFor(spec.tag, byTag.value, props.alarms, {
      sense: spec.sense,
      on: spec.on,
      off: spec.off,
    }),
  })),
)

/** El número termina justo antes de su unidad, nunca debajo. */
const valueX = (r: Reading): number => BOX_W - 6 - runWidth(r.unit, 7) - (r.unit ? 5 : 0)
const valueSize = (r: Reading): number => fitSize(r.text, r.unit, BOX_W, [12.5, 11.5, 10.5, 9.5])

/** La segunda línea del globo se comprime si el lazo es largo (301-86). */
const loopFit = (loop: string): number | undefined => (loop.length > 5 ? 26 : undefined)

/* --- Geometría ------------------------------------------------------- */

const path = (points: Array<[number, number]>): string =>
  points.map(([x, y], i) => `${i ? 'L' : 'M'}${x} ${y}`).join(' ')

/** Punta de flecha en el último tramo, orientada según su dirección. */
function arrowAt(points: Array<[number, number]>): string {
  const end = points[points.length - 1]
  const before = points[points.length - 2]
  if (!end || !before) return ''
  const [x, y] = end
  const dx = Math.sign(x - before[0])
  const dy = Math.sign(y - before[1])
  const s = 5
  if (dx !== 0) return `${x} ${y} ${x - dx * s} ${y - s} ${x - dx * s} ${y + s}`
  return `${x} ${y} ${x - s} ${y - dy * s} ${x + s} ${y - dy * s}`
}

/** La caja de lectura sale a un lado u otro del globo. */
const boxX = (r: Instrument): number =>
  r.spec.align === 'left' ? r.spec.x - 16 - BOX_W : r.spec.x + 16
</script>

<template>
  <svg
    :viewBox="`0 0 ${plan.width} ${plan.height}`"
    :style="{ minWidth: `${plan.width * 0.62}px` }"
    class="block w-full"
    role="img"
    :aria-label="plan.title"
  >
    <defs>
      <clipPath v-for="n in plan.nodes.filter((n) => n.fill)" :id="`${uid}-${n.id}`" :key="n.id">
        <rect :x="n.x - 38" :y="n.y - 46" width="76" height="84" rx="8" />
      </clipPath>
    </defs>

    <!-- 1. Líneas de proceso -->
    <g :stroke="INK.line" fill="none" stroke-width="2" stroke-linejoin="miter">
      <path
        v-for="(line, i) in plan.lines"
        :key="`l${i}`"
        :d="path(line.points)"
        :stroke-width="line.signal ? 1 : 2"
        :stroke-dasharray="line.signal ? '4 3' : undefined"
      />
    </g>
    <g :fill="INK.line">
      <polygon
        v-for="(line, i) in plan.lines.filter((l) => l.arrow)"
        :key="`a${i}`"
        :points="arrowAt(line.points)"
      />
    </g>

    <!-- 2. Tomas de instrumento. Van debajo del equipo: una línea de
         puntos por encima de una bomba la convierte en otra cosa. -->
    <g :stroke="INK.dim" stroke-width="1" stroke-dasharray="4 3">
      <line
        v-for="r in readings.filter((r) => r.spec.anchor)"
        :key="`t${r.spec.tag}`"
        :x1="r.spec.anchor![0]"
        :y1="r.spec.anchor![1]"
        :x2="r.spec.x"
        :y2="r.spec.y"
      />
    </g>

    <!-- 3. Equipo -->
    <g v-for="node in plan.nodes" :key="node.id">
      <!-- Bomba: círculo con el triángulo de impulsión -->
      <template v-if="node.kind === 'pump'">
        <circle
          :cx="node.x"
          :cy="node.y"
          r="18"
          :fill="nodeFill(node)"
          :stroke="nodeStroke(node)"
          stroke-width="1.5"
        />
        <polygon
          :points="`${node.x - 6} ${node.y - 9} ${node.x - 6} ${node.y + 9} ${node.x + 9} ${node.y}`"
          :fill="running(node) === true ? INK.text : INK.stroke"
        />
      </template>

      <!-- Válvula: la pajarita de siempre -->
      <template v-else-if="node.kind === 'valve'">
        <polygon
          :points="`${node.x - 17} ${node.y - 12} ${node.x - 17} ${node.y + 12} ${node.x + 17} ${node.y - 12} ${node.x + 17} ${node.y + 12}`"
          :fill="nodeFill(node)"
          :stroke="nodeStroke(node)"
          stroke-width="1.5"
        />
        <line
          :x1="node.x"
          :y1="node.y"
          :x2="node.x"
          :y2="node.y - 20"
          :stroke="nodeStroke(node)"
          stroke-width="1.5"
        />
        <rect
          :x="node.x - 9"
          :y="node.y - 26"
          width="18"
          height="6"
          :fill="INK.fill"
          :stroke="nodeStroke(node)"
          stroke-width="1.5"
        />
      </template>

      <!-- Regulador: válvula con actuador de membrana -->
      <template v-else-if="node.kind === 'regulator'">
        <polygon
          :points="`${node.x - 17} ${node.y - 12} ${node.x - 17} ${node.y + 12} ${node.x + 17} ${node.y - 12} ${node.x + 17} ${node.y + 12}`"
          :fill="INK.fill"
          :stroke="INK.stroke"
          stroke-width="1.5"
        />
        <line
          :x1="node.x"
          :y1="node.y"
          :x2="node.x"
          :y2="node.y - 22"
          :stroke="INK.stroke"
          stroke-width="1.5"
        />
        <path
          :d="`M${node.x - 14} ${node.y - 22} A14 9 0 0 1 ${node.x + 14} ${node.y - 22} Z`"
          :fill="INK.fill"
          :stroke="INK.stroke"
          stroke-width="1.5"
        />
      </template>

      <!-- Filtro: cuerpo con el lecho rayado -->
      <template v-else-if="node.kind === 'filter'">
        <rect
          :x="node.x - 28"
          :y="node.y - 22"
          width="56"
          height="44"
          :fill="INK.fill"
          :stroke="INK.stroke"
          stroke-width="1.5"
        />
        <line
          v-for="k in 3"
          :key="k"
          :x1="node.x - 22"
          :x2="node.x + 22"
          :y1="node.y - 12 + k * 9"
          :y2="node.y - 12 + k * 9"
          :stroke="INK.stroke"
          stroke-width="1"
          stroke-dasharray="3 3"
        />
      </template>

      <!-- Depósito: cilindro vertical con el nivel dentro. El número
           exacto lo da el LT; esto da el vistazo. -->
      <template v-else-if="node.kind === 'tank'">
        <rect
          :x="node.x - 38"
          :y="node.y - 46"
          width="76"
          height="84"
          rx="8"
          :fill="INK.fill"
          :stroke="INK.stroke"
          stroke-width="1.5"
        />
        <template v-if="levelOf(node) !== null">
          <g :clip-path="`url(#${uid}-${node.id})`">
            <rect
              :x="node.x - 38"
              :y="node.y + 38 - levelOf(node)! * 84"
              width="76"
              :height="levelOf(node)! * 84"
              :fill="INK.live"
            />
            <line
              :x1="node.x - 38"
              :x2="node.x + 38"
              :y1="node.y + 38 - levelOf(node)! * 84"
              :y2="node.y + 38 - levelOf(node)! * 84"
              :stroke="INK.line"
              stroke-width="1.5"
            />
          </g>
        </template>
      </template>

      <!-- Precalentador: intercambiador con el serpentín -->
      <template v-else-if="node.kind === 'heater'">
        <circle
          :cx="node.x"
          :cy="node.y"
          r="26"
          :fill="INK.fill"
          :stroke="INK.stroke"
          stroke-width="1.5"
        />
        <path
          :d="`M${node.x - 16} ${node.y} q8 -12 16 0 q8 12 16 0`"
          fill="none"
          :stroke="INK.stroke"
          stroke-width="1.5"
        />
      </template>

      <!-- Medidor: placa de orificio sobre la línea -->
      <template v-else-if="node.kind === 'meter'">
        <rect
          :x="node.x - 26"
          :y="node.y - 16"
          width="52"
          height="32"
          :fill="INK.fill"
          :stroke="INK.stroke"
          stroke-width="1.5"
        />
        <line
          :x1="node.x"
          :y1="node.y - 16"
          :x2="node.x"
          :y2="node.y + 16"
          :stroke="INK.stroke"
          stroke-width="1.5"
        />
      </template>

      <!-- Dosificadora: bomba de membrana con el depósito de odorante -->
      <template v-else-if="node.kind === 'dosing'">
        <rect
          :x="node.x - 20"
          :y="node.y - 16"
          width="40"
          height="32"
          :fill="INK.fill"
          :stroke="INK.stroke"
          stroke-width="1.5"
        />
        <polygon
          :points="`${node.x - 7} ${node.y - 8} ${node.x - 7} ${node.y + 8} ${node.x + 8} ${node.y}`"
          :fill="INK.stroke"
        />
      </template>

      <!-- Barra: el trazo grueso del unifilar, con el nudo de cada
           derivación marcado. Un empalme sin punto es un cruce. -->
      <template v-else-if="node.kind === 'busbar'">
        <line
          :x1="node.x - (node.span ?? 340)"
          :x2="node.x + (node.span ?? 340)"
          :y1="node.y"
          :y2="node.y"
          :stroke="INK.stroke"
          stroke-width="5"
          stroke-linecap="round"
        />
        <circle
          v-for="tap in node.taps ?? []"
          :key="tap"
          :cx="tap"
          :cy="node.y"
          r="4"
          :fill="INK.stroke"
        />
      </template>

      <!-- Seccionador: cuchilla intercalada en la línea. Cerrada hace
           puente entre los dos contactos; abierta se levanta y deja el
           corte a la vista. -->
      <template v-else-if="node.kind === 'disconnector'">
        <!-- Contacto fijo: la barrita vertical del plano. Es lo que
             distingue una cuchilla cerrada de un trozo de cable. -->
        <line
          :x1="node.x + 18"
          :y1="node.y - 8"
          :x2="node.x + 18"
          :y2="node.y + 8"
          :stroke="INK.stroke"
          stroke-width="2"
        />
        <line
          :x1="node.x - 18"
          :y1="node.y"
          :x2="node.x + 16"
          :y2="node.y"
          :stroke="INK.stroke"
          stroke-width="3"
          stroke-linecap="round"
          :transform="
            running(node) === false ? `rotate(-38 ${node.x - 18} ${node.y})` : undefined
          "
        />
        <circle :cx="node.x - 18" :cy="node.y" r="3.5" :fill="INK.stroke" />
      </template>

      <!-- Interruptor: el cuadro relleno cuando está cerrado -->
      <template v-else-if="node.kind === 'breaker'">
        <rect
          :x="node.x - 13"
          :y="node.y - 13"
          width="26"
          height="26"
          :fill="running(node) === true ? INK.live : INK.bg"
          :stroke="INK.stroke"
          stroke-width="2"
        />
      </template>

      <!-- Transformador: los dos círculos, con la flecha del regulador -->
      <template v-else-if="node.kind === 'transformer'">
        <circle
          :cx="node.x - 12"
          :cy="node.y"
          r="20"
          :fill="INK.bg"
          :stroke="INK.stroke"
          stroke-width="1.5"
        />
        <circle
          :cx="node.x + 12"
          :cy="node.y"
          r="20"
          fill="none"
          :stroke="INK.stroke"
          stroke-width="1.5"
        />
        <line
          :x1="node.x + 26"
          :y1="node.y + 22"
          :x2="node.x - 22"
          :y2="node.y - 22"
          :stroke="INK.stroke"
          stroke-width="1.5"
        />
        <polygon
          :points="`${node.x - 24} ${node.y - 24} ${node.x - 13} ${node.y - 20} ${node.x - 19} ${node.y - 12}`"
          :fill="INK.stroke"
        />
      </template>

      <!-- Salida a red: el triángulo apunta a donde se va la energía -->
      <template v-else-if="node.kind === 'load'">
        <polygon
          :points="`${node.x - 12} ${node.y - 14} ${node.x - 12} ${node.y + 14} ${node.x + 14} ${node.y}`"
          :fill="INK.bg"
          :stroke="INK.stroke"
          stroke-width="1.5"
        />
      </template>

      <template v-else>
        <rect
          :x="node.x - 22"
          :y="node.y - 13"
          width="44"
          height="26"
          :fill="INK.fill"
          :stroke="INK.stroke"
          stroke-width="1.5"
          stroke-dasharray="4 3"
        />
      </template>

      <!-- 4. Rótulo y piloto. El texto lleva perfil del color del fondo:
           una toma que lo cruce pasa por detrás en vez de tacharlo. -->
      <text
        v-if="node.label"
        :x="node.x"
        :y="labelY(node)"
        text-anchor="middle"
        font-family="ui-monospace, monospace"
        font-size="9"
        letter-spacing="1.2"
        paint-order="stroke"
        :stroke="INK.bg"
        stroke-width="3.5"
        stroke-linejoin="round"
      >
        <template v-if="pilot(node)">
          <tspan :fill="pilot(node)!.ink">●</tspan>
          <tspan dx="4" :fill="INK.dim">{{ node.label }}</tspan>
          <tspan dx="6" font-size="8" :fill="pilot(node)!.ink">{{ pilot(node)!.word }}</tspan>
        </template>
        <tspan v-else :fill="INK.dim">{{ node.label }}</tspan>
      </text>
    </g>

    <!-- 5. Instrumentos: globo y caja de lectura, encima de todo -->
    <g v-for="r in readings" :key="r.spec.tag">
      <circle
        :cx="r.spec.x"
        :cy="r.spec.y"
        r="16"
        :fill="INK.fill"
        :stroke="TONE_INK[r.tone]"
        :stroke-width="r.tone === 'alarm' ? 2.5 : 1.5"
      />
      <!-- La raya del globo: instrumento accesible desde la sala. Es
           convención ISA-5.1, y aquí es cierta de todos: todo lo que se
           dibuja viaja por el enlace. -->
      <line
        :x1="r.spec.x - 16"
        :y1="r.spec.y"
        :x2="r.spec.x + 16"
        :y2="r.spec.y"
        :stroke="INK.dim"
        stroke-width="0.75"
      />
      <text
        :x="r.spec.x"
        :y="r.spec.y - 3.5"
        text-anchor="middle"
        :fill="TONE_INK[r.tone]"
        font-family="ui-monospace, monospace"
        font-size="7.5"
        letter-spacing="0.4"
      >
        {{ r.spec.tag.split('-')[0] }}
      </text>
      <text
        :x="r.spec.x"
        :y="r.spec.y + 9.5"
        text-anchor="middle"
        :fill="INK.dim"
        font-family="ui-monospace, monospace"
        font-size="7.5"
        :textLength="loopFit(r.spec.tag.split('-').slice(1).join('-'))"
        lengthAdjust="spacingAndGlyphs"
      >
        {{ r.spec.tag.split('-').slice(1).join('-') }}
      </text>

      <!-- Caja de lectura -->
      <g :transform="`translate(${boxX(r)} ${r.spec.y - BOX_H / 2})`">
        <rect
          :width="BOX_W"
          :height="BOX_H"
          :fill="INK.fill"
          :stroke="r.tone === 'alarm' ? INK.alarm : INK.rail"
          :stroke-width="r.tone === 'alarm' ? 1.5 : 1"
        />

        <!-- Digital: piloto y palabra. No hay número que dar, y «1» no
             es una respuesta a «¿está la bomba en marcha?». -->
        <text
          v-if="r.pilot"
          x="9"
          :y="BOX_H / 2 + 3.5"
          font-family="ui-monospace, monospace"
          font-size="9.5"
          font-weight="600"
          letter-spacing="0.6"
        >
          <tspan :fill="r.pilot.ink">●</tspan>
          <tspan dx="5" :fill="r.pilot.ink">{{ r.pilot.word }}</tspan>
        </text>

        <template v-else>
          <text
            :x="valueX(r)"
            y="14"
            text-anchor="end"
            :fill="TONE_INK[r.tone]"
            font-family="ui-monospace, monospace"
            :font-size="valueSize(r)"
            font-weight="600"
          >
            {{ r.text }}
          </text>
          <text
            :x="BOX_W - 6"
            y="14"
            text-anchor="end"
            :fill="INK.dim"
            font-family="ui-monospace, monospace"
            font-size="7"
          >
            {{ r.unit }}
          </text>

          <!-- La regleta: dónde cae la lectura en su escala, con las
               muescas de alarma. La única tinta que se mueve. -->
          <template v-if="r.position !== null">
            <line
              :x1="RAIL_X"
              y1="22"
              :x2="RAIL_X + RAIL_W"
              y2="22"
              :stroke="INK.rail"
              stroke-width="2"
            />
            <line
              v-for="(n, i) in r.notches"
              :key="i"
              :x1="RAIL_X + n.at * RAIL_W"
              :x2="RAIL_X + n.at * RAIL_W"
              y1="18.5"
              y2="25.5"
              :stroke="n.active ? INK.alarm : INK.warn"
              stroke-width="1"
            />
            <circle
              :cx="RAIL_X + r.position * RAIL_W"
              cy="22"
              r="2.5"
              :fill="TONE_INK[r.tone] === INK.text ? INK.line : TONE_INK[r.tone]"
            />
          </template>
        </template>
      </g>
    </g>
  </svg>
</template>
