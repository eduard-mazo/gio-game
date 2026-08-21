<script setup lang="ts">
/**
 * Una lectura con su calidad.
 *
 * La calidad **nunca** se codifica solo con color: cada estado tiene además
 * su propia forma de escribirse, y son deliberadamente distintas entre sí.
 *
 *   buena          el número, normal
 *   obsoleta       el número en cursiva, con la antigüedad al lado
 *   mala           `— — —`, nunca un número. Un valor verosímil y falso es
 *                  peor que un hueco, porque alguien confiará en él
 *   sin conexión   el último valor tachado, o un guion si no hubo ninguno
 */
import { computed } from 'vue'

import type { TagSample } from '../contracts'

interface Props {
  tag: TagSample
  /** Reloj compartido, para que todas las antigüedades avancen a la vez. */
  now: number
  /** Segundos tras los cuales una lectura se considera obsoleta. */
  staleAfter: number
}

const props = defineProps<Props>()

/** Segundos desde que el campo selló el dato. */
const age = computed(() => {
  if (!props.tag.source_ts) return null
  return Math.max(0, (props.now - Date.parse(props.tag.source_ts)) / 1000)
})

/**
 * Calidad efectiva.
 *
 * El servidor decide `bad` y `not_connected`: son cosas que el cliente no
 * puede saber. Pero la **obsolescencia hay que calcularla también aquí**,
 * de forma continua. Si dejaran de llegar frames —el enlace muere, el
 * servidor se cae, la partida se pausa— la última foto diría «buena» para
 * siempre, y esa es precisamente la situación en la que un operario no
 * debe fiarse de lo que ve.
 *
 * No contradice que la calidad la derive el servidor: es la misma regla de
 * antigüedad, aplicada contra el reloj local por si deja de haber quien la
 * aplique al otro lado.
 */
const quality = computed(() => {
  const reported = props.tag.quality
  if (reported === 'bad' || reported === 'not_connected') return reported
  if (age.value !== null && age.value > props.staleAfter) return 'stale'
  return reported
})

const text = computed(() => {
  const { value, precision, kind } = props.tag
  if (value === null) return null
  if (kind === 'digital') return value >= 0.5 ? 'ON' : 'OFF'
  return value.toFixed(precision)
})
</script>

<template>
  <span class="inline-flex items-baseline gap-1.5 font-mono tabular-nums">
    <!-- Mala: sin número, con marca de avería -->
    <template v-if="quality === 'bad'">
      <span class="text-signal-alert" :title="`${tag.tag}: lectura no válida`">— — —</span>
      <span class="text-[9px] uppercase tracking-wider text-signal-alert">avería</span>
    </template>

    <!-- Sin conexión: último valor tachado, o nada si nunca llegó -->
    <template v-else-if="quality === 'not_connected'">
      <span v-if="text" class="text-slate-600 line-through">{{ text }}</span>
      <span v-else class="text-slate-600">—</span>
      <span class="text-[9px] uppercase tracking-wider text-slate-500">sin enlace</span>
    </template>

    <!-- Obsoleta: el valor sigue, pero se dice que ya no es de fiar -->
    <template v-else-if="quality === 'stale'">
      <span class="italic text-signal-warn">{{ text }}</span>
      <span class="text-[9px] text-signal-warn">
        hace {{ age !== null ? age.toFixed(0) : '?' }} s
      </span>
    </template>

    <!-- Buena -->
    <template v-else>
      <span class="text-slate-100">{{ text }}</span>
      <span v-if="tag.unit" class="text-[10px] text-slate-500">{{ tag.unit }}</span>
    </template>
  </span>
</template>
