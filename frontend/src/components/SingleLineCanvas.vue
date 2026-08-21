<script setup lang="ts">
/**
 * El unifilar de la subestación.
 *
 * Es un dibujo distinto del P&ID, no una variante suya, y por eso vive en
 * su propio componente. Un P&ID se lee siguiendo el fluido de izquierda a
 * derecha; un unifilar se lee **de arriba abajo**, que es como baja la
 * tensión: la línea de 110 entra por su celda, la barra la reparte, el
 * transformador la parte en dos y cada mitad cae a su barra y sale por su
 * celda. Forzar la subestación al idioma del P&ID sería enseñar mal el
 * oficio.
 *
 * Tres cosas que este dibujo hace y el otro no:
 *
 * **El color dice tensión.** 110 gris, 44 morado, 13,2 azul. Es la
 * convención de las salas de despacho y hace un trabajo que ningún otro
 * elemento hace: decir qué está unido a qué sin seguir la línea con el
 * dedo. Van deliberadamente apagados —tintes, no colores— porque el color
 * saturado sigue siendo de las alarmas.
 *
 * **Las lecturas van en columna, no en globos.** Una celda es una columna
 * de números al lado de su eje, siempre en el mismo orden. Puesto así,
 * comparar dos salidas es leer dos columnas; con globos repartidos sería
 * buscarlos primero.
 *
 * **La maniobra se ve en el símbolo.** Cuchilla levantada es seccionador
 * abierto, cuadro hueco es interruptor abierto — y encima, el piloto con la
 * palabra. Un unifilar sin estado de maniobra es un plano de proyecto, no
 * una pantalla de operación.
 */
import { computed } from 'vue'

import {
  INK,
  LEVEL_INK,
  TONE_INK,
  readingFor,
  runWidth,
  type DiagramAlarm,
  type DiagramValue,
  type Reading,
} from '../lib/diagramReadings'
import type { DiagramNode, DiagramPanel, ProcessDiagram } from '../lib/plantDiagrams'

interface Props {
  plan: ProcessDiagram
  values: DiagramValue[]
  alarms: DiagramAlarm[]
}

const props = defineProps<Props>()

const byTag = computed(() => new Map(props.values.map((v) => [v.tag, v])))

const ink = (node: { level?: keyof typeof LEVEL_INK }): string =>
  node.level ? LEVEL_INK[node.level] : INK.stroke

/* --- Maniobra --------------------------------------------------------- */

/** ¿Está cerrado? `null` si no lo señaliza o no llega el dato. */
function closed(node: DiagramNode): boolean | null {
  if (!node.state) return null
  const sample = byTag.value.get(node.state)
  if (!sample || sample.value === null) return null
  return sample.value >= 0.5
}

/**
 * Señaliza estado pero no ha llegado: el símbolo se dibuja a trazos.
 *
 * Un cuadro hueco dice «abierto», y decirlo de un interruptor del que no se
 * sabe nada es inventarse la mitad de la maniobra. Sin dato, el símbolo lo
 * dice: a trazos no es una posición, es una ausencia.
 */
const unknown = (node: DiagramNode): boolean => Boolean(node.state) && closed(node) === null

/** El piloto del aparato: verde cerrado, rojo abierto, nada si no hay dato. */
function pilot(node: DiagramNode): { ink: string; word: string } | null {
  const state = closed(node)
  if (state === null) return null
  return state
    ? { ink: INK.on, word: node.on ?? 'CERRADO' }
    : { ink: INK.off, word: node.off ?? 'ABIERTO' }
}

/**
 * El enclavamiento, que no es lo mismo que el estado.
 *
 * Un seccionador enclavado no ha actuado: es que no se le deja actuar. Y un
 * 86 puesto no es un interruptor abierto: es un interruptor que no cerrará
 * aunque se le mande. Las dos cosas son la respuesta a «lo he mandado y no
 * hace nada», así que van escritas, no deducidas.
 */
function interlock(
  node: DiagramNode,
): { ink: string; word: string; tag: string; hint: string } | null {
  if (!node.interlock) return null
  const sample = byTag.value.get(node.interlock)
  if (!sample || sample.value === null) return null
  const set = sample.value >= 0.5
  return {
    // La etiqueta va delante de la palabra a propósito: «LIBRE» a secas no
    // dice de qué está libre, y de eso depende si el aparato obedecerá.
    tag: node.interlock,
    word: set ? (node.interlockWord ?? 'ENCLAVADO') : (node.interlockFree ?? 'LIBRE'),
    ink: set ? INK.alarm : INK.on,
    hint: node.interlockHint ?? node.interlock,
  }
}

/* --- Lecturas --------------------------------------------------------- */

const reading = (tag: string): Reading => readingFor(tag, byTag.value, props.alarms)

/** Las columnas, ya resueltas: una celda es su título y sus lecturas. */
const columns = computed(() =>
  (props.plan.panels ?? []).map((panel: DiagramPanel) => ({
    panel,
    rows: panel.tags.map((tag) => reading(tag)),
  })),
)

/* --- Geometría -------------------------------------------------------- */

const PANEL_W = 168
const ROW_H = 26

const panelHeight = (rows: number): number => 22 + rows * ROW_H + 6

const path = (points: Array<[number, number]>): string =>
  points.map(([x, y], i) => `${i ? 'L' : 'M'}${x} ${y}`).join(' ')

/** El número se achica antes que salirse de su columna. */
function valueSize(r: Reading): number {
  for (const size of [13, 12, 11, 10]) {
    if (runWidth(r.text, size) <= 62) return size
  }
  return 9.5
}

/** Los tres círculos del transformador de tres devanados. */
const winding = (node: DiagramNode): Array<{ cx: number; cy: number; ink: string }> => [
  { cx: node.x, cy: node.y - 20, ink: LEVEL_INK.hv },
  { cx: node.x - 24, cy: node.y + 22, ink: LEVEL_INK.mv },
  { cx: node.x + 24, cy: node.y + 22, ink: LEVEL_INK.lv },
]
</script>

<template>
  <svg
    :viewBox="`0 0 ${plan.width} ${plan.height}`"
    :style="{ minWidth: `${plan.width * 0.72}px` }"
    class="block w-full"
    role="img"
    :aria-label="plan.title"
  >
    <!-- 1. Conexiones. Cada tramo con el color de su tensión: es lo que
         permite ver de un vistazo qué cuelga de qué. -->
    <g fill="none" stroke-width="2" stroke-linejoin="miter">
      <path
        v-for="(line, i) in plan.lines"
        :key="`l${i}`"
        :d="path(line.points)"
        :stroke="line.level ? LEVEL_INK[line.level] : INK.line"
      />
    </g>

    <!-- 2. Barras. Van más gruesas que las celdas porque son otra cosa: no
         un aparato, sino el sitio donde se juntan todos. -->
    <g v-for="bus in plan.busbars ?? []" :key="bus.id">
      <line
        :x1="bus.x1"
        :x2="bus.x2"
        :y1="bus.y"
        :y2="bus.y"
        :stroke="LEVEL_INK[bus.level]"
        stroke-width="6"
        stroke-linecap="round"
      />
      <circle
        v-for="tap in bus.taps ?? []"
        :key="tap"
        :cx="tap"
        :cy="bus.y"
        r="4"
        :fill="LEVEL_INK[bus.level]"
      />
      <!-- La tensión es de la barra, no de un aparato: por eso va rotulada
           en ella y no en un globo colgando de un equipo. -->
      <template v-if="bus.meter">
        <text
          :x="bus.x1"
          :y="bus.y + 22"
          :fill="TONE_INK[reading(bus.meter).tone]"
          font-family="ui-monospace, monospace"
          font-size="14"
          font-weight="600"
          paint-order="stroke"
          :stroke="INK.bg"
          stroke-width="3.5"
        >
          {{ reading(bus.meter).text }}
          <tspan :fill="INK.dim" font-size="8" font-weight="400">
            {{ reading(bus.meter).unit }}
          </tspan>
        </text>
      </template>
      <text
        :x="bus.labelAt === 'left' ? bus.x1 : bus.x2"
        :y="bus.y - 12"
        :text-anchor="bus.labelAt === 'left' ? 'start' : 'end'"
        :fill="LEVEL_INK[bus.level]"
        font-family="ui-monospace, monospace"
        font-size="9"
        letter-spacing="1.6"
        paint-order="stroke"
        :stroke="INK.bg"
        stroke-width="3"
      >
        {{ bus.label }}
      </text>
    </g>

    <!-- 3. Aparamenta -->
    <g v-for="node in plan.nodes" :key="node.id">
      <!-- Llegada de la red: no es un equipo de la subestación, es de dónde
           viene la energía. -->
      <template v-if="node.kind === 'source'">
        <circle
          :cx="node.x"
          :cy="node.y"
          r="16"
          :fill="INK.fill"
          :stroke="ink(node)"
          stroke-width="1.5"
        />
        <path
          :d="`M${node.x - 9} ${node.y} q4.5 -7 9 0 q4.5 7 9 0`"
          fill="none"
          :stroke="ink(node)"
          stroke-width="1.5"
        />
        <text
          :x="node.x"
          :y="node.y - 26"
          text-anchor="middle"
          :fill="INK.dim"
          font-family="ui-monospace, monospace"
          font-size="9"
          letter-spacing="1.4"
        >
          {{ node.label }}
        </text>
      </template>

      <!-- Seccionador: cuchilla vertical. Cerrada hace puente entre los dos
           contactos; abierta se levanta y deja el corte a la vista. -->
      <template v-else-if="node.kind === 'disconnector'">
        <line
          :x1="node.x - 8"
          :x2="node.x + 8"
          :y1="node.y + 16"
          :y2="node.y + 16"
          :stroke="ink(node)"
          stroke-width="2"
        />
        <line
          :x1="node.x"
          :y1="node.y - 16"
          :x2="node.x"
          :y2="node.y + 14"
          :stroke="ink(node)"
          stroke-width="3"
          stroke-linecap="round"
          :stroke-dasharray="unknown(node) ? '4 3' : undefined"
          :transform="closed(node) === false ? `rotate(38 ${node.x} ${node.y - 16})` : undefined"
        />
        <circle :cx="node.x" :cy="node.y - 16" r="3.5" :fill="ink(node)" />
      </template>

      <!-- Interruptor: el cuadro, relleno cuando está cerrado. Es el único
           aparato que corta con carga, y por eso es el único que se maniobra
           con la línea en tensión. -->
      <template v-else-if="node.kind === 'breaker'">
        <rect
          :x="node.x - 13"
          :y="node.y - 13"
          width="26"
          height="26"
          :fill="closed(node) === true ? INK.live : INK.bg"
          :stroke="ink(node)"
          stroke-width="2"
          :stroke-dasharray="unknown(node) ? '4 3' : undefined"
        />
      </template>

      <!-- Transformador de intensidad: de aquí sale el número de la columna
           y aquí mira la protección. -->
      <template v-else-if="node.kind === 'ct'">
        <circle
          :cx="node.x"
          :cy="node.y"
          r="9"
          fill="none"
          :stroke="ink(node)"
          stroke-width="1.5"
        />
      </template>

      <!-- Transformador de tres devanados: un primario y dos secundarios,
           cada círculo del color de su tensión. La flecha es el regulador de
           tomas, que es uno solo para los dos secundarios. -->
      <template v-else-if="node.kind === 'transformer3'">
        <circle
          v-for="(w, i) in winding(node)"
          :key="i"
          :cx="w.cx"
          :cy="w.cy"
          r="24"
          :fill="INK.bg"
          :stroke="w.ink"
          stroke-width="1.5"
        />
        <line
          :x1="node.x - 30"
          :y1="node.y + 6"
          :x2="node.x + 22"
          :y2="node.y - 46"
          :stroke="INK.stroke"
          stroke-width="1.5"
        />
        <polygon
          :points="`${node.x + 24} ${node.y - 48} ${node.x + 13} ${node.y - 44} ${node.x + 19} ${node.y - 36}`"
          :fill="INK.stroke"
        />
      </template>

      <!-- Salida: el triángulo apunta a donde se va la energía. -->
      <template v-else-if="node.kind === 'load'">
        <polygon
          :points="`${node.x - 12} ${node.y - 14} ${node.x + 12} ${node.y - 14} ${node.x} ${node.y + 12}`"
          :fill="INK.bg"
          :stroke="ink(node)"
          stroke-width="1.5"
        />
        <text
          :x="node.x"
          :y="node.y + 30"
          text-anchor="middle"
          :fill="INK.dim"
          font-family="ui-monospace, monospace"
          font-size="9"
          letter-spacing="1.4"
        >
          {{ node.label }}
        </text>
      </template>

      <!-- 4. Rótulo, piloto y enclavamiento, a la izquierda del eje de la
           celda. Las lecturas van a la derecha: una regla para todo el
           dibujo es una regla que no hay que aprender dos veces. -->
      <template v-if="node.label && node.kind !== 'source' && node.kind !== 'load'">
        <text
          :x="node.x - (node.kind === 'transformer3' ? 52 : 24)"
          :y="
            node.kind === 'transformer3' ? node.y - 16 : node.y + (interlock(node) ? -2 : 3)
          "
          text-anchor="end"
          font-family="ui-monospace, monospace"
          font-size="9"
          letter-spacing="1.1"
          paint-order="stroke"
          :stroke="INK.bg"
          stroke-width="3.5"
          stroke-linejoin="round"
        >
          <template v-if="pilot(node)">
            <tspan :fill="INK.dim">{{ node.label }}</tspan>
            <tspan dx="6" font-size="8" :fill="pilot(node)!.ink">{{ pilot(node)!.word }}</tspan>
            <tspan dx="5" :fill="pilot(node)!.ink">●</tspan>
          </template>
          <tspan v-else :fill="INK.dim">{{ node.label }}</tspan>
        </text>
        <text
          v-if="interlock(node)"
          :x="node.x - 24"
          :y="node.y + 11"
          text-anchor="end"
          font-family="ui-monospace, monospace"
          font-size="8"
          letter-spacing="0.8"
          paint-order="stroke"
          :stroke="INK.bg"
          stroke-width="3.5"
          stroke-linejoin="round"
          :fill="interlock(node)!.ink"
        >
          <title>{{ interlock(node)!.hint }}</title>
          {{ interlock(node)!.tag }} {{ interlock(node)!.word }} ●
        </text>
      </template>
    </g>

    <!-- 5. Columnas de lectura, una por celda -->
    <g v-for="col in columns" :key="col.panel.id">
      <g :transform="`translate(${col.panel.x} ${col.panel.y})`">
        <rect
          x="0"
          y="0"
          :width="PANEL_W"
          :height="panelHeight(col.rows.length)"
          fill="#1b212a"
        />
        <!-- El filete del color de la tensión ata la columna a su celda. -->
        <rect x="0" y="0" width="2.5" :height="panelHeight(col.rows.length)" :fill="LEVEL_INK[col.panel.level]" />
        <text
          x="10"
          y="14"
          :fill="LEVEL_INK[col.panel.level]"
          font-family="ui-monospace, monospace"
          font-size="8"
          letter-spacing="1.3"
        >
          {{ col.panel.title }}
        </text>

        <g v-for="(row, i) in col.rows" :key="row.tag" :transform="`translate(0 ${22 + i * ROW_H})`">
          <rect
            v-if="row.tone === 'alarm'"
            x="5"
            y="1"
            :width="PANEL_W - 10"
            :height="ROW_H - 4"
            fill="none"
            :stroke="INK.alarm"
            stroke-width="1.5"
          />
          <text
            x="10"
            y="13"
            :fill="INK.dim"
            font-family="ui-monospace, monospace"
            font-size="7.5"
            letter-spacing="0.4"
          >
            {{ row.tag }}
          </text>
          <text
            v-if="row.pilot"
            x="66"
            y="14"
            font-family="ui-monospace, monospace"
            font-size="9.5"
            font-weight="600"
          >
            <tspan :fill="row.pilot.ink">●</tspan>
            <tspan dx="5" :fill="row.pilot.ink">{{ row.pilot.word }}</tspan>
          </text>
          <template v-else>
            <text
              x="130"
              y="14"
              text-anchor="end"
              :fill="TONE_INK[row.tone]"
              font-family="ui-monospace, monospace"
              :font-size="valueSize(row)"
              font-weight="600"
            >
              {{ row.text }}
            </text>
            <text
              :x="PANEL_W - 8"
              y="14"
              text-anchor="end"
              :fill="INK.dim"
              font-family="ui-monospace, monospace"
              font-size="7"
            >
              {{ row.unit }}
            </text>
            <!-- La regleta: dónde cae la lectura en su escala, con las
                 muescas de alarma. Solo donde hay algo que vigilar. -->
            <template v-if="row.position !== null && row.notches.length">
              <line
                x1="66"
                y1="20"
                :x2="PANEL_W - 8"
                y2="20"
                :stroke="INK.rail"
                stroke-width="2"
              />
              <line
                v-for="(n, k) in row.notches"
                :key="k"
                :x1="66 + n.at * (PANEL_W - 74)"
                :x2="66 + n.at * (PANEL_W - 74)"
                y1="16.5"
                y2="23.5"
                :stroke="n.active ? INK.alarm : INK.warn"
                stroke-width="1"
              />
              <circle
                :cx="66 + row.position * (PANEL_W - 74)"
                cy="20"
                r="2.5"
                :fill="TONE_INK[row.tone] === INK.text ? INK.line : TONE_INK[row.tone]"
              />
            </template>
          </template>
        </g>
      </g>
    </g>

    <!-- 6. El cajetín: la placa de características, que no cambia nunca y
         por eso va en gris y en una esquina. -->
    <g v-if="plan.plate" :transform="`translate(${plan.plate.x} ${plan.plate.y})`">
      <rect x="0" y="0" width="236" height="72" fill="none" :stroke="INK.rail" stroke-width="1" />
      <text
        v-for="(line, i) in plan.plate.lines"
        :key="i"
        x="10"
        :y="18 + i * 15"
        :fill="i === 0 ? INK.text : INK.dim"
        font-family="ui-monospace, monospace"
        :font-size="i === 0 ? 10 : 8.5"
        letter-spacing="0.6"
      >
        {{ line }}
      </text>
    </g>
  </svg>
</template>
