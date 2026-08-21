<script setup lang="ts">
/**
 * Palanca de rearme: un pulsador con muelle, no un interruptor.
 *
 * Los rearmes del sistema (CB-131-R, SSV-201-R) actúan **por flanco**: el
 * enclavamiento se cae en el instante en que la palanca baja, y no vuelve a
 * caerse hasta que alguien la suelta y la vuelve a bajar. Con un interruptor
 * de dos estados el operario podía dejarla puesta, y entonces el 86 se
 * rearmaba solo tick tras tick: contamos 24 reenganches en 900 s. Un
 * enclavamiento que se puede sujetar no es un enclavamiento.
 *
 * Así que el mando también tiene muelle. Se manda 1 al apretar y 0 al
 * soltar, incluido el caso de soltar fuera del botón o perder el foco —si
 * el 0 no llegara, la palanca se quedaría sujeta desde el lado del cliente,
 * que es exactamente el fallo que esto existe para no tener.
 *
 * Con teclado funciona igual: `keydown` baja y `keyup` suelta, así que
 * mantener pulsado el espacio es mantener la palanca, y no una ráfaga de
 * pulsaciones.
 */
import { ref } from 'vue'

interface Props {
  /** Lo que dice el botón en reposo. */
  label: string
  /** Y mientras se sujeta. */
  heldLabel: string
  /** Señalización de retorno: lo que el proceso dice que está recibiendo. */
  value: number
}

defineProps<Props>()

const emit = defineEmits<{ press: [value: number] }>()

const held = ref(false)

function down(): void {
  if (held.value) return
  held.value = true
  emit('press', 1)
}

function up(): void {
  if (!held.value) return
  held.value = false
  emit('press', 0)
}
</script>

<template>
  <button
    type="button"
    class="shrink-0 select-none rounded border px-3 py-1.5 font-mono text-[11px] font-semibold uppercase tracking-wider transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
    :class="
      held || value >= 0.5
        ? 'border-signal-warn/70 bg-signal-warn/20 text-signal-warn'
        : 'border-slate-600 bg-panel-700 text-slate-300 hover:text-slate-100'
    "
    :aria-pressed="held"
    @pointerdown.prevent="down"
    @pointerup="up"
    @pointerleave="up"
    @pointercancel="up"
    @blur="up"
    @keydown.space.enter.prevent="down"
    @keyup.space.enter.prevent="up"
  >
    {{ held || value >= 0.5 ? heldLabel : label }}
  </button>
</template>
