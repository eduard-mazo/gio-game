<script setup lang="ts">
/**
 * El mando del operario: dial de jog y pulsador, encima del canvas.
 *
 * Solo aparece con puntero grueso. Con teclado estorbaría y, peor, el
 * pulsador robaría la barra espaciadora al tener el foco: se accionaría dos
 * veces cada vez.
 *
 * Por qué un dial y no un joystick de consola
 * -------------------------------------------
 * Todo lo demás en esta aplicación está en el idioma de una consola
 * industrial: filete de un píxel, monoespaciada, color reservado para lo
 * anormal. Un pad translúcido de videojuego encima de eso suena a otra
 * cosa. Un operario que recorre una planta con el móvil en la mano lleva un
 * pendant, y un pendant tiene una rueda de jog: disco opaco, marcas de eje
 * grabadas y el aro que se enciende por el lado hacia el que empujas. Es el
 * mismo mando y dice de qué máquina forma parte.
 *
 * El tamaño no es fijo. En vertical cabe el disco entero; en apaisado, un
 * móvil deja doscientos y pico píxeles de alto y un disco de siete rem se
 * comería la escena, así que va contra la altura de la ventana. El
 * recorrido del pulgar lo mide el composable del disco de verdad, así que
 * encoger no descoloca nada.
 */
import { computed } from 'vue'
import type { ComponentPublicInstance } from 'vue'

import { THUMB_RATIO, type TouchPad } from '../composables/useTouchPad'

interface Props {
  pad: TouchPad
  /** Texto del pulsador. Lo pone la escena según lo que haya delante. */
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

const thumbSize = `${THUMB_RATIO * 100}%`

/**
 * Qué eje manda ahora mismo.
 *
 * Enciende el cuarto del aro hacia el que se empuja. No es adorno: con el
 * pulgar tapando el disco, el borde es lo único del mando que se sigue
 * viendo, y en una diagonal larga es lo que confirma que el mando responde.
 */
const axis = computed(() => {
  if (!held.value) return null
  const x = thumbX.value
  const y = thumbY.value
  if (Math.hypot(x, y) < 6) return null
  return Math.abs(x) >= Math.abs(y) ? (x < 0 ? 'left' : 'right') : y < 0 ? 'up' : 'down'
})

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
  <div v-if="coarse" class="mando pointer-events-none absolute inset-0 z-10 select-none">
    <div
      :ref="bindStick"
      aria-hidden="true"
      class="dial pointer-events-auto absolute touch-none rounded-full border bg-panel-900/90"
      :class="held ? 'border-signal-data/70' : 'border-slate-600/70'"
      @pointerdown.prevent="down"
      @pointermove.prevent="move"
      @pointerup="up"
      @pointercancel="up"
    >
      <!-- Las cuatro marcas de eje, grabadas en el disco. El cuarto activo
           se enciende; los otros tres se quedan donde estaban. -->
      <span
        v-for="dir in ['up', 'right', 'down', 'left'] as const"
        :key="dir"
        class="marca"
        :class="[`marca-${dir}`, axis === dir ? 'bg-signal-data' : 'bg-slate-600/70']"
      ></span>

      <span
        class="absolute left-1/2 top-1/2 rounded-full border border-signal-data/60 bg-signal-data/25"
        :class="held ? '' : 'transition-transform duration-150 ease-out'"
        :style="{
          width: thumbSize,
          height: thumbSize,
          transform: `translate(-50%, -50%) translate(${thumbX}px, ${thumbY}px)`,
        }"
      ></span>
    </div>

    <button
      type="button"
      :aria-disabled="!enabled"
      :aria-label="action"
      class="pulsador pointer-events-auto absolute touch-none rounded-full border-2 px-2 font-mono text-[10px] font-bold uppercase leading-tight tracking-wider transition-colors active:translate-y-px"
      :class="
        enabled
          ? 'border-signal-ok/70 bg-signal-ok/20 text-signal-ok'
          : 'border-slate-700 bg-panel-900/90 text-slate-600'
      "
      @pointerdown.prevent="press"
    >
      {{ action }}
    </button>
  </div>
</template>

<style scoped>
/*
 * Una medida manda sobre las dos: el diámetro del disco. El pulsador va a
 * cuatro quintos del disco, que es la proporción de un pendant de verdad —
 * la mano izquierda dirige y la derecha confirma, y la que confirma no
 * necesita tanto sitio.
 *
 * `svh` y no `vh`: en un móvil `vh` cuenta lo que tapa la barra del
 * navegador, y el mando acabaría medio debajo de ella. La zona segura suma
 * el hueco del gesto de inicio en los teléfonos sin botón.
 */
.mando {
  --dial: min(7rem, 22svh);
  --borde: calc(1.25rem + env(safe-area-inset-bottom, 0px));
}

.dial {
  width: var(--dial);
  height: var(--dial);
  bottom: var(--borde);
  left: calc(1.25rem + env(safe-area-inset-left, 0px));
}

.pulsador {
  width: calc(var(--dial) * 0.8);
  height: calc(var(--dial) * 0.8);
  bottom: var(--borde);
  right: calc(1.25rem + env(safe-area-inset-right, 0px));
}

/* Marcas de eje: dos píxeles de ancho, pegadas al aro por dentro. */
.marca {
  position: absolute;
  border-radius: 1px;
  transition: background-color 120ms linear;
}

.marca-up,
.marca-down {
  left: 50%;
  width: 2px;
  height: 9%;
  transform: translateX(-50%);
}

.marca-left,
.marca-right {
  top: 50%;
  height: 2px;
  width: 9%;
  transform: translateY(-50%);
}

.marca-up {
  top: 7%;
}
.marca-down {
  bottom: 7%;
}
.marca-left {
  left: 7%;
}
.marca-right {
  right: 7%;
}

@media (prefers-reduced-motion: reduce) {
  .marca {
    transition: none;
  }
}
</style>
