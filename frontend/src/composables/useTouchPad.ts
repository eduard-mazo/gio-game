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

import { onBeforeUnmount, onMounted, ref, type Ref } from 'vue'

/** Radio util del joystick, en pixeles de pantalla. */
const STICK_RADIUS = 44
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
  const coarse = ref(false)

  let query: MediaQueryList | null = null

  function read(ev: PointerEvent): void {
    const base = stickBase.value
    if (!base) return

    const r = base.getBoundingClientRect()
    let dx = ev.clientX - (r.left + r.width / 2)
    let dy = ev.clientY - (r.top + r.height / 2)

    const len = Math.hypot(dx, dy)
    if (len > STICK_RADIUS) {
      dx = (dx / len) * STICK_RADIUS
      dy = (dy / len) * STICK_RADIUS
    }
    thumbX.value = dx
    thumbY.value = dy

    const nx = dx / STICK_RADIUS
    const ny = dy / STICK_RADIUS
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

  function sync(): void {
    coarse.value = query?.matches ?? false
    onPointerMode?.(coarse.value)
  }

  onMounted(() => {
    // Puntero grueso es la senal honesta: una tableta con raton no necesita
    // el mando y un movil si, sea cual sea el ancho de la pantalla. Se sigue
    // escuchando porque un teclado bluetooth cambia el modo sin recargar.
    query = window.matchMedia('(pointer: coarse)')
    query.addEventListener('change', sync)
    sync()
  })

  onBeforeUnmount(() => {
    query?.removeEventListener('change', sync)
    query = null
  })

  return { stick, coarse, stickBase, held, thumbX, thumbY, down, move, up }
}
