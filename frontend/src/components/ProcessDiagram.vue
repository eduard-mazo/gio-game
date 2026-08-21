<script setup lang="ts">
/**
 * El sinóptico: el marco común de los dos dibujos.
 *
 * Dentro va uno de dos, y no son variantes el uno del otro:
 *
 *   - el **P&ID** de agua y gas, que se lee siguiendo el fluido de
 *     izquierda a derecha;
 *   - el **unifilar** de la subestación, que se lee de arriba abajo,
 *     siguiendo el escalón de tensión.
 *
 * Lo que sí comparten es el marco: el cajetín con el título, la leyenda de
 * las tintas y la regla de que el dibujo desborda a lo ancho antes que
 * encogerse hasta ser ilegible. Un plano al 40 % no es un plano pequeño, es
 * un borrón.
 *
 * Los dos puestos que lo usan —campo y centro de control— le pasan la misma
 * lista normalizada de lecturas. El campo la monta con la foto del proceso,
 * así que nunca hay huecos; el centro, con lo que el enlace ha conseguido
 * entregar, y ahí sí los hay. Esa diferencia es media aplicación: si el
 * sinóptico del centro se alimentara del estado del campo, no habría forma
 * de ver un enlace roto.
 */
import { computed } from 'vue'

import PidCanvas from './PidCanvas.vue'
import SingleLineCanvas from './SingleLineCanvas.vue'

import { INK, LEVEL_INK, type DiagramAlarm, type DiagramValue } from '../lib/diagramReadings'
import { PROCESS_DIAGRAMS, type ProcessDiagram } from '../lib/plantDiagrams'
import type { Domain } from '../contracts'

export type { DiagramValue, DiagramAlarm }

interface Props {
  domain: Domain
  values: DiagramValue[]
  alarms?: DiagramAlarm[]
  /** Rótulo del cajetín, si se quiere sustituir el del plano. */
  title?: string
}

const props = withDefaults(defineProps<Props>(), { alarms: () => [], title: '' })

const plan = computed<ProcessDiagram>(() => PROCESS_DIAGRAMS[props.domain])

/** Un plano con barras es un unifilar. No hay más que preguntar. */
const isSingleLine = computed(() => (plan.value.busbars?.length ?? 0) > 0)

/**
 * La leyenda dice lo que significa cada tinta, y se dibuja con esas tintas.
 * En el unifilar hay tres más —una por tensión—, así que la leyenda las
 * añade: un color que no está en la leyenda es un color que el operario
 * tiene que adivinar.
 */
const legend = computed(() => {
  const common = [
    { ink: INK.on, shape: 'dot', text: 'en servicio' },
    { ink: INK.off, shape: 'dot', text: isSingleLine.value ? 'abierto o bloqueado' : 'parado o bloqueado' },
    { ink: INK.warn, shape: 'tick', text: 'cerca del límite' },
    { ink: INK.alarm, shape: 'box', text: 'alarma' },
  ]
  if (!isSingleLine.value) return common
  return [
    { ink: LEVEL_INK.hv, shape: 'bar', text: '110 kV' },
    { ink: LEVEL_INK.mv, shape: 'bar', text: '44 kV' },
    { ink: LEVEL_INK.lv, shape: 'bar', text: '13,2 kV' },
    ...common,
  ]
})
</script>

<template>
  <figure class="mimic overflow-hidden rounded border border-slate-700/60 bg-[#171c23]">
    <figcaption
      class="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-b border-slate-700/50 px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.18em] text-slate-400"
    >
      <span>{{ title || plan.title }}</span>

      <span class="legend flex flex-wrap items-center gap-3 tracking-normal normal-case text-slate-500">
        <span v-for="item in legend" :key="item.text" class="flex items-center gap-1.5">
          <i
            aria-hidden="true"
            :class="{
              'h-1.5 w-1.5 rounded-full': item.shape === 'dot',
              'h-1.5 w-1.5': item.shape === 'tick',
              'h-1 w-4 rounded-full': item.shape === 'bar',
              'h-2 w-3 border': item.shape === 'box',
            }"
            :style="
              item.shape === 'box' ? { borderColor: item.ink } : { background: item.ink }
            "
          />
          {{ item.text }}
        </span>
      </span>
    </figcaption>

    <!-- El dibujo desborda a lo ancho antes que encogerse hasta ser
         ilegible: un plano al 40 % no es un plano pequeño, es un borrón. -->
    <div class="overflow-x-auto">
      <SingleLineCanvas v-if="isSingleLine" :plan="plan" :values="values" :alarms="alarms" />
      <PidCanvas v-else :plan="plan" :values="values" :alarms="alarms" />
    </div>
  </figure>
</template>

<style scoped>
/*
 * La leyenda se retira cuando el plano va en columna estrecha —el puesto de
 * campo la tiene en 400 px—, y no antes. Se mide el ancho del propio
 * cajetín, no el de la ventana: el mismo componente vive en una columna de
 * 400 px y en un panel de 1200, y la ventana no distingue esos dos casos.
 */
.mimic {
  container-type: inline-size;
}

@container (max-width: 620px) {
  .legend {
    display: none;
  }
}
</style>
