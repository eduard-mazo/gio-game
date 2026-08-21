<script setup lang="ts">
/**
 * Tendencia historica de una serie de GIO.
 *
 * Se separa de `SensorChart` porque resuelve otro problema. Aquella dibuja
 * una ventana viva de valores igualmente espaciados: el eje es el indice y
 * eso basta porque las muestras llegan a ritmo fijo. Aqui las muestras
 * vienen de una consulta, y **no estan igualmente espaciadas**: un hueco de
 * enlace, un cubo sin datos o un cambio de agregacion dejan separaciones
 * distintas. Pintarlas por indice enderezaria el hueco y mentiria sobre
 * cuando paso cada cosa, que es justo lo unico que se le pide a un
 * historiador.
 *
 * Asi que el eje X es tiempo de verdad, y un hueco se ve como un hueco.
 *
 * El eje abarca el RANGO CONSULTADO, no la extension del dato: si se piden
 * seis horas y solo hay tres minutos archivados, hay que verlo. Pero eso
 * mismo aplasta la serie contra un borde y la deja ilegible, asi que
 * `ajustar` permite encoger el eje a lo que hay — diciendolo, nunca de
 * tapadillo.
 */
import { computed, ref } from 'vue'

import type { GioSeries } from '../contracts'

interface Props {
  series: GioSeries
  /** Extremos del rango consultado, para que el eje no dependa de los datos. */
  desde: string | null
  hasta: string | null
  /** Encoge el eje a la extension del dato en vez del rango pedido. */
  ajustar?: boolean
}

const props = withDefaults(defineProps<Props>(), { ajustar: false })

const W = 640
const H = 150
const PAD = { t: 12, r: 12, b: 22, l: 48 }

const hover = ref<number | null>(null)

const escala = computed(() => {
  const valores = props.series.puntos.map((p) => p.valor)
  const instantes = props.series.puntos.map((p) => Date.parse(p.fecha))
  const ajustable = props.ajustar && instantes.length > 1
  const t0 = ajustable
    ? Math.min(...instantes)
    : props.desde
      ? Date.parse(props.desde)
      : 0
  const t1 = ajustable ? Math.max(...instantes) : props.hasta ? Date.parse(props.hasta) : 1
  // Un margen del 8 % arriba y abajo: una linea pegada al borde superior
  // parece saturada aunque no lo este.
  const min = valores.length ? Math.min(...valores) : 0
  const max = valores.length ? Math.max(...valores) : 1
  const margen = (max - min || Math.abs(max) || 1) * 0.08
  return { t0, t1: Math.max(t1, t0 + 1), min: min - margen, max: max + margen }
})

const puntos = computed(() => {
  const { t0, t1, min, max } = escala.value
  const anchoUtil = W - PAD.l - PAD.r
  const altoUtil = H - PAD.t - PAD.b
  const rango = max - min || 1
  return props.series.puntos.map((p, i) => ({
    i,
    valor: p.valor,
    fecha: p.fecha,
    x: PAD.l + ((Date.parse(p.fecha) - t0) / (t1 - t0)) * anchoUtil,
    y: PAD.t + altoUtil - ((p.valor - min) / rango) * altoUtil,
  }))
})

const camino = computed(() =>
  puntos.value.map((p, i) => `${i ? 'L' : 'M'}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' '),
)

const hora = (iso: string): string =>
  new Date(iso).toLocaleTimeString('es-ES', { hour12: false })

/** Cuatro marcas en el eje de valores, incluidos los dos extremos. */
const marcas = computed(() => {
  const { min, max } = escala.value
  const altoUtil = H - PAD.t - PAD.b
  return [0, 1, 2, 3].map((k) => {
    const valor = min + ((max - min) * k) / 3
    return { valor, y: PAD.t + altoUtil - (altoUtil * k) / 3 }
  })
})

function onMove(event: MouseEvent): void {
  const caja = (event.currentTarget as SVGElement).getBoundingClientRect()
  const x = ((event.clientX - caja.left) / caja.width) * W
  let mejor: number | null = null
  let distancia = Infinity
  for (const p of puntos.value) {
    const d = Math.abs(p.x - x)
    if (d < distancia) {
      distancia = d
      mejor = p.i
    }
  }
  hover.value = mejor
}

const senalado = computed(() =>
  hover.value === null ? null : (puntos.value[hover.value] ?? null),
)

const cifra = (v: number): string =>
  Math.abs(v) >= 100 ? v.toFixed(0) : Math.abs(v) >= 1 ? v.toFixed(2) : v.toFixed(3)
</script>

<template>
  <figure class="rounded border border-slate-700/60 bg-panel-900/60 p-3">
    <figcaption class="mb-1 flex flex-wrap items-baseline justify-between gap-2">
      <span class="font-mono text-[11px] text-slate-300">{{ series.etiqueta }}</span>
      <span class="font-mono text-[10px] text-slate-600">
        {{ series.puntos.length }} puntos<template v-if="series.unidades">
          · {{ series.unidades }}</template
        ><template v-if="ajustar && series.puntos.length > 1"> · eje ajustado al dato</template>
      </span>
    </figcaption>

    <p
      v-if="!series.puntos.length"
      class="py-6 text-center font-mono text-[11px] text-slate-600"
    >
      Sin datos en el rango consultado.
    </p>

    <svg
      v-else
      :viewBox="`0 0 ${W} ${H}`"
      class="w-full"
      role="img"
      :aria-label="`Tendencia de ${series.etiqueta}`"
      @mousemove="onMove"
      @mouseleave="hover = null"
    >
      <!-- Rejilla y escala de valores: sin numeros, una tendencia es un adorno -->
      <g>
        <line
          v-for="m in marcas"
          :key="m.y"
          :x1="PAD.l"
          :x2="W - PAD.r"
          :y1="m.y"
          :y2="m.y"
          stroke="#334155"
          stroke-width="0.5"
          stroke-dasharray="2 4"
        />
        <text
          v-for="m in marcas"
          :key="`t${m.y}`"
          :x="PAD.l - 6"
          :y="m.y + 3"
          text-anchor="end"
          class="fill-slate-600 font-mono"
          font-size="9"
        >
          {{ cifra(m.valor) }}
        </text>
      </g>

      <path :d="camino" fill="none" stroke="#3987e5" stroke-width="1.5" />

      <!-- Extremos del EJE. Sin ajustar son los del rango pedido, para que
           una serie que empieza tarde se vea empezar tarde. -->
      <text :x="PAD.l" :y="H - 6" class="fill-slate-600 font-mono" font-size="9">
        {{ hora(new Date(escala.t0).toISOString()) }}
      </text>
      <text
        :x="W - PAD.r"
        :y="H - 6"
        text-anchor="end"
        class="fill-slate-600 font-mono"
        font-size="9"
      >
        {{ hora(new Date(escala.t1).toISOString()) }}
      </text>

      <g v-if="senalado">
        <line
          :x1="senalado.x"
          :x2="senalado.x"
          :y1="PAD.t"
          :y2="H - PAD.b"
          stroke="#64748b"
          stroke-width="0.5"
        />
        <circle :cx="senalado.x" :cy="senalado.y" r="3" fill="#3987e5" />
      </g>
    </svg>

    <p v-if="senalado" class="mt-1 text-right font-mono text-[10px] text-slate-400">
      {{ hora(senalado.fecha) }} · {{ cifra(senalado.valor) }} {{ series.unidades }}
    </p>
  </figure>
</template>
