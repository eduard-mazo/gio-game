/**
 * Mando tactil para las vistas de planta.
 *
 * En un movil no hay flechas ni ESPACIO: sin esto la escena se ve entera
 * pero el operario se queda plantado. Los controles se dibujan en HTML
 * sobre el canvas (ver `TouchPad.vue`), no dentro de Phaser, para que
 * hereden el lenguaje visual del resto de la interfaz y no los deforme el
 * zoom de la camara.
 *
 * El vector es un objeto plano, no un `ref`: lo lee el bucle de Phaser
 * sesenta veces por segundo y no hace falta que Vue se entere.
 */

import { ref, type Ref } from 'vue'

import { useCoarsePointer } from './usePointerMode'

/**
 * El pulgar, como fraccion del disco.
 *
 * De aqui sale TODO: el tamano del pulgar en la plantilla y el recorrido
 * maximo aqui. Antes eran dos numeros sueltos —48 px de pulgar y 44 px de
 * radio util sobre un disco de 112— y no cuadraban: el pulgar se salia del
 * aro doce pixeles antes de llegar al tope. Con una sola razon no pueden
 * volver a discrepar, y el disco puede cambiar de tamano con la pantalla
 * sin que nadie recalcule nada.
 */
export const THUMB_RATIO = 0.42

/** Por debajo de esto el pulgar cuenta como centrado. */
const STICK_DEADZONE = 0.2

export interface TouchPad {
  /** Vector de mando en [-1, 1]. Lo escribe el joystick, lo lee el bucle. */
  readonly stick: { x: number; y: number }
  /** Puntero grueso: hay dedo, no raton. */
  coarse: Ref<boolean>
  stickBase: Ref<HTMLElement | null>
  held: Ref<boolean>
  thumbX: Ref<number>
  thumbY: Ref<number>
  down(ev: PointerEvent): void
  move(ev: PointerEvent): void
  up(ev: PointerEvent): void
}

/**
 * @param onPointerMode se invoca cuando cambia el tipo de puntero, para que
 *   la escena pueda renombrar sus carteles de ayuda («ESPACIO» vs «pulsa»).
 */
export function useTouchPad(onPointerMode?: (coarse: boolean) => void): TouchPad {
  const stick = { x: 0, y: 0 }
  const stickBase = ref<HTMLElement | null>(null)
  const thumbX = ref(0)
  const thumbY = ref(0)
  const held = ref(false)
  const coarse = useCoarsePointer(onPointerMode)

  function read(ev: PointerEvent): void {
    const base = stickBase.value
    if (!base) return

    const r = base.getBoundingClientRect()
    // El recorrido se mide del disco de verdad, no de una constante: asi el
    // mando puede encoger en un movil apaisado y seguir respondiendo igual.
    const travel = (r.width * (1 - THUMB_RATIO)) / 2
    let dx = ev.clientX - (r.left + r.width / 2)
    let dy = ev.clientY - (r.top + r.height / 2)

    const len = Math.hypot(dx, dy)
    if (len > travel) {
      dx = (dx / len) * travel
      dy = (dy / len) * travel
    }
    thumbX.value = dx
    thumbY.value = dy

    const nx = travel > 0 ? dx / travel : 0
    const ny = travel > 0 ? dy / travel : 0
    // La zona muerta evita que el personaje derive solo por apoyar el dedo.
    const moving = Math.hypot(nx, ny) >= STICK_DEADZONE
    stick.x = moving ? nx : 0
    stick.y = moving ? ny : 0
  }

  function down(ev: PointerEvent): void {
    held.value = true
    // Capturar el puntero mantiene el mando aunque el dedo se salga del
    // circulo, que es justo lo que pasa al correr en diagonal.
    stickBase.value?.setPointerCapture(ev.pointerId)
    read(ev)
  }

  function move(ev: PointerEvent): void {
    if (held.value) read(ev)
  }

  function up(ev: PointerEvent): void {
    held.value = false
    if (stickBase.value?.hasPointerCapture(ev.pointerId)) {
      stickBase.value.releasePointerCapture(ev.pointerId)
    }
    thumbX.value = 0
    thumbY.value = 0
    stick.x = 0
    stick.y = 0
  }

  return { stick, coarse, stickBase, held, thumbX, thumbY, down, move, up }
}
