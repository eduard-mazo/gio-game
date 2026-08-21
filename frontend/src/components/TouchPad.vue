<script setup lang="ts">
/**
 * Joystick y boton de accion, superpuestos al canvas.
 *
 * Solo aparece con puntero grueso. Con teclado estorbaria y, peor, el
 * boton robaria la barra espaciadora al tener el foco: se accionaria dos
 * veces cada vez.
 */
import type { ComponentPublicInstance } from 'vue'

import type { TouchPad } from '../composables/useTouchPad'

interface Props {
  pad: TouchPad
  /** Texto del boton. Lo pone la escena segun lo que haya delante. */
  action: string
  /** Hay algo accionable al alcance. */
  enabled: boolean
}

const props = defineProps<Props>()

const emit = defineEmits<{ act: [] }>()

// Se desestructura para que la plantilla desenvuelva los `ref` sola: dentro
// de un objeto no lo hace, y `pad.coarse.value` por todas partes se lee mal.
// La identidad del mando no cambia en toda la vida del componente.
const { coarse, held, thumbX, thumbY, down, move, up } = props.pad

// Ref de plantilla como funcion: `ref="stickBase"` exigiria exponer el ref
// suelto en el ambito, y entonces nadie lo leeria desde aqui.
function bindStick(el: Element | ComponentPublicInstance | null): void {
  props.pad.stickBase.value = el as HTMLElement | null
}

function press(): void {
  if (props.enabled) emit('act')
}
</script>

<template>
  <div v-if="coarse" class="pointer-events-none absolute inset-0 z-10 select-none">
    <div
      :ref="bindStick"
      aria-hidden="true"
      class="pointer-events-auto absolute bottom-5 left-5 h-28 w-28 touch-none rounded-full border bg-panel-900/55 backdrop-blur-sm transition-colors"
      :class="held ? 'border-signal-data/70' : 'border-slate-600/70'"
      @pointerdown.prevent="down"
      @pointermove.prevent="move"
      @pointerup="up"
      @pointercancel="up"
    >
      <span
        class="absolute left-1/2 top-1/2 h-12 w-12 rounded-full border border-signal-data/60 bg-signal-data/20"
        :class="held ? '' : 'transition-transform duration-150 ease-out'"
        :style="{ transform: `translate(-50%, -50%) translate(${thumbX}px, ${thumbY}px)` }"
      ></span>
    </div>

    <button
      type="button"
      :aria-disabled="!enabled"
      :aria-label="action"
      class="pointer-events-auto absolute bottom-7 right-5 h-20 w-20 touch-none rounded-full border px-1 font-mono text-[10px] font-bold uppercase leading-tight tracking-wider transition-colors active:translate-y-px"
      :class="
        enabled
          ? 'border-signal-ok/70 bg-signal-ok/20 text-signal-ok'
          : 'border-slate-700 bg-panel-900/55 text-slate-600'
      "
      @pointerdown.prevent="press"
    >
      {{ action }}
    </button>
  </div>
</template>
