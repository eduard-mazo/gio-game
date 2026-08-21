<script setup lang="ts">
/**
 * El registro del medidor: ruedas de ciclómetro, la última en rojo.
 *
 * Es el número por el que se discute. El centro de control lo ve en una
 * tabla; aquí se ve como se ve en la pared de una casa — porque quien mira
 * esta pantalla está en la casa, no en la sala.
 *
 * Las ruedas giran **siempre hacia arriba**, también al pasar de 9 a 0. Cada
 * tira lleva un cero de más al final: para dar la vuelta se sube hasta ese
 * cero duplicado y se salta al de verdad con la transición apagada, así que
 * el ojo no ve el salto. Sin ese cero, cada vuelta daría un latigazo hacia
 * atrás — y eso no lo hace ningún contador.
 */
import { onBeforeUnmount, reactive, watch } from 'vue'

const props = withDefaults(
  defineProps<{
    /** Lectura acumulada del medidor. */
    value: number
    /** Unidad del acumulado: kWh, m³. */
    unit: string
    /** Cuántas ruedas enteras. Cinco y una décima, como un contador doméstico. */
    digits?: number
  }>(),
  { digits: 5 },
)

/** Altura de una cifra, en rem. La comparte el CSS de abajo. */
const STEP = 1.7
const ROLL_MS = 340
/**
 * Lo que dura el salto invisible.
 *
 * Tiene que ser suficiente para que el navegador pinte un cuadro con la
 * transición apagada y no tanto como para que se note la rueda parada.
 */
const SNAP_MS = 60

interface Wheel {
  /** Posición en la tira: 0-9 son las cifras y 10 es el cero duplicado. */
  index: number
  /** Verdadero durante el salto invisible del cero duplicado al cero real. */
  snapping: boolean
  /** Verdadero mientras la rueda está dando la vuelta. */
  busy: boolean
  /**
   * Destino que llegó a mitad de vuelta.
   *
   * Se guarda en vez de descartarse: descartándolo, una rueda rápida se
   * quedaba con una cifra vieja hasta la siguiente lectura, y un contador
   * cuyas ruedas no coinciden entre sí no es un contador, es un adorno.
   */
  queued: number | null
}

const wheels = reactive<Wheel[]>([])
const timers: number[] = []

function digitsOf(value: number): number[] {
  const total = props.digits + 1
  const capped = Math.min(Math.max(value, 0), 10 ** props.digits - 0.1)
  const text = capped.toFixed(1).replace('.', '').padStart(total, '0').slice(-total)
  return [...text].map(Number)
}

function point(wheel: Wheel, target: number): void {
  if (wheel.busy) {
    wheel.queued = target
    return
  }

  const current = wheel.index % 10
  if (target === current) return

  if (target > current) {
    wheel.index = target
    return
  }

  // Vuelta completa: se sube al cero de más y se recoloca sin animación.
  //
  // Los dos pasos van con temporizador y NO con `requestAnimationFrame`. Con
  // rAF, una pestaña en segundo plano —que es donde va a estar este puesto
  // media partida— deja de recibir cuadros, la rueda se queda a medias y no
  // vuelve a aceptar lecturas. Los temporizadores se retrasan en segundo
  // plano, pero llegan.
  wheel.busy = true
  wheel.index = 10
  timers.push(
    window.setTimeout(() => {
      wheel.snapping = true
      wheel.index = 0
    }, ROLL_MS),
    window.setTimeout(() => {
      wheel.snapping = false
      wheel.busy = false
      const pendiente = wheel.queued ?? target
      wheel.queued = null
      point(wheel, pendiente)
    }, ROLL_MS + SNAP_MS),
  )
}

watch(
  () => [props.value, props.digits] as const,
  () => {
    const target = digitsOf(props.value)
    if (wheels.length !== target.length) {
      wheels.splice(
        0,
        wheels.length,
        ...target.map((d) => ({ index: d, snapping: false, busy: false, queued: null })),
      )
      return
    }
    target.forEach((d, i) => {
      const wheel = wheels[i]
      if (wheel) point(wheel, d)
    })
  },
  { immediate: true },
)

onBeforeUnmount(() => timers.forEach((t) => window.clearTimeout(t)))
</script>

<template>
  <div class="flex items-end gap-2">
    <div
      class="flex gap-px rounded-[2px] bg-recibo-tinta p-px"
      role="img"
      :aria-label="`${value.toFixed(1)} ${unit}`"
    >
      <span
        v-for="(wheel, i) in wheels"
        :key="i"
        class="wheel"
        :class="i === wheels.length - 1 ? 'wheel--decima' : 'wheel--entera'"
        aria-hidden="true"
      >
        <span
          class="strip"
          :class="{ 'strip--snap': wheel.snapping }"
          :style="{ transform: `translateY(-${wheel.index * STEP}rem)` }"
        >
          <b v-for="n in 11" :key="n">{{ (n - 1) % 10 }}</b>
        </span>
      </span>
    </div>
    <span class="pb-1 font-mono text-[10px] lowercase tracking-wide text-recibo-cian">
      {{ unit }}
    </span>
  </div>
</template>

<style scoped>
.wheel {
  display: block;
  overflow: hidden;
  width: 1.15rem;
  height: 1.7rem;
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 1.05rem;
  text-align: center;
  /* El degradado es la curvatura del tambor: una rueda de contador está más
     oscura arriba y abajo porque se va yendo. Sin él, esto son seis
     rectángulos con cifras dentro. */
  background-image: linear-gradient(
    180deg,
    rgba(0, 0, 0, 0.34) 0%,
    rgba(0, 0, 0, 0) 30%,
    rgba(0, 0, 0, 0) 70%,
    rgba(0, 0, 0, 0.34) 100%
  );
}

.wheel--entera {
  background-color: #f4f0e7;
  color: #1b1f24;
}

/* La rueda de las décimas va en rojo, como en el contador de la pared: es
   la que no se apunta al leer, y el color está ahí para recordarlo. */
.wheel--decima {
  background-color: #a4243b;
  color: #f4f0e7;
}

.strip {
  display: block;
  transition: transform 340ms cubic-bezier(0.32, 0.72, 0.3, 1);
}

/* El salto del cero duplicado al cero real tiene que ser instantáneo: es
   justo lo que no se debe ver. */
.strip--snap {
  transition: none;
}

@media (prefers-reduced-motion: reduce) {
  .strip {
    transition: none;
  }
}

.strip > b {
  display: block;
  height: 1.7rem;
  line-height: 1.7rem;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}
</style>
