<script setup lang="ts">
/**
 * El puesto del usuario del servicio.
 *
 * Es la única pantalla del simulador que no es una consola. Las otras tres
 * son ISA-101: gris de proceso, color reservado para lo anormal, densidad
 * alta. Esta es un papel impreso a dos tintas sobre el escritorio, porque
 * quien la mira no está en una sala de control: está en su casa, mirando el
 * recibo y la caja del contador.
 *
 * Esa diferencia es el tema del puesto. La asimetría de información entre el
 * barrio y la empresa —el usuario ve lo que su medidor dice, la sala ve lo
 * que de verdad pasó— se ve aquí antes de leer un solo número.
 *
 * Lo que esta pantalla NO enseña
 * ------------------------------
 * El consumo real. Si el medidor está frenado o hay una conexión directa,
 * aquí no se nota: el recibo dice lo que dice el medidor, igual que el de
 * verdad. La diferencia solo existe en el balance del centro de control, y
 * encontrarla es su trabajo.
 */
import { computed } from 'vue'

import HintTip from './HintTip.vue'
import MeterRegister from './MeterRegister.vue'
import type { Domain, HomeFrame } from '../contracts'
import { DOMAIN_LABELS, METER_STATE_HINTS, METER_STATE_LABELS } from '../lib/labels'

const props = defineProps<{ frame: HomeFrame | null }>()
const emit = defineEmits<{ (e: 'appliance', key: string, on: boolean): void }>()

/** Orden fijo de los servicios: el mismo del recibo y el del balance. */
const ORDER: readonly Domain[] = ['energy', 'water', 'gas']

const readings = computed(() =>
  ORDER.map((domain) => props.frame?.readings.find((r) => r.domain === domain)).filter(
    (r): r is NonNullable<typeof r> => r !== undefined,
  ),
)

/** Los usos que se manejan, con los de base al final: no se tocan. */
const appliances = computed(() =>
  [...(props.frame?.appliances ?? [])].sort(
    (a, b) => Number(a.locked) - Number(b.locked) || a.label.localeCompare(b.label),
  ),
)

const encendidos = computed(() => appliances.value.filter((a) => a.on && !a.locked).length)

/** La hora del barrio, en reloj de pared. */
const clock = computed(() => {
  const h = props.frame?.hour ?? 0
  const hh = Math.floor(h)
  const mm = Math.floor((h - hh) * 60)
  return `${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}`
})

/**
 * Qué franja del día es.
 *
 * No es adorno: explica por qué la punta cae cuando cae. A las seis de la
 * tarde el barrio entero enciende la ducha, y quien está en este puesto
 * tiene derecho a saber que forma parte de eso.
 */
const franja = computed(() => {
  const h = props.frame?.hour ?? 0
  if (h < 5) return 'Madrugada · el barrio duerme'
  if (h < 8) return 'Punta de la mañana · duchas y estufas'
  if (h < 12) return 'Media mañana · lavadoras'
  if (h < 14) return 'Almuerzo'
  if (h < 17) return 'Tarde · aire acondicionado'
  if (h < 21) return 'Punta de la tarde · enciende todo el mundo'
  return 'Noche'
})

/** El sello del talón. Rechazado se dice «sin normalizar», que es lo que es. */
const sello = computed(() => (props.frame ? METER_STATE_LABELS[props.frame.state] : ''))
const selloTinta = computed(() =>
  props.frame?.state === 'authorized' ? 'text-recibo-cian' : 'text-recibo-carmin',
)

function toggle(key: string, on: boolean): void {
  emit('appliance', key, on)
}
</script>

<template>
  <div class="min-h-0 flex-1 overflow-y-auto">
    <p v-if="!frame" class="ind-card p-8 text-center font-mono text-sm text-slate-500">
      Esperando la acometida…
    </p>

    <!-- El recibo. Ancho de columna de lectura, no de pantalla: un papel no
         se ensancha porque tengas un monitor grande. -->
    <article
      v-else
      class="recibo mx-auto w-full max-w-3xl bg-recibo-papel text-recibo-tinta shadow-panel"
    >
      <!-- Cabecera: membrete, número de recibo y ciclo -->
      <header class="border-b-[3px] border-recibo-cian px-6 pb-3 pt-5 sm:px-8">
        <div class="flex flex-wrap items-end justify-between gap-3">
          <div>
            <p class="font-mono text-[9px] uppercase tracking-[0.34em] text-recibo-cian">
              E.S.P. simulada
            </p>
            <h2 class="mt-0.5 font-mono text-xl font-semibold tracking-tight sm:text-2xl">
              Industrial RPG System
            </h2>
            <p class="mt-0.5 font-mono text-[11px] text-recibo-sombra">
              Cuenta de cobro de agua, gas y energía · ciclo en curso
            </p>
          </div>

          <!-- El reloj del barrio. Va en la cabecera porque es la fecha de
               este recibo: todo lo de abajo pasa a esta hora. -->
          <div class="text-right">
            <p class="flex items-center justify-end gap-1 font-mono text-[9px] uppercase tracking-[0.2em] text-recibo-cian">
              Hora del barrio
              <HintTip tip="home.hour" placement="left" />
            </p>
            <p class="font-mono text-2xl font-semibold tabular-nums leading-none">{{ clock }}</p>
            <p class="mt-1 font-mono text-[10px] text-recibo-sombra">{{ franja }}</p>
          </div>
        </div>
      </header>

      <!-- Datos del suscriptor: la rejilla de campos del recibo -->
      <dl class="grid grid-cols-2 gap-px border-b border-recibo-sombra/50 bg-recibo-sombra/40 sm:grid-cols-4">
        <div v-for="campo in [
          { k: 'NIU', v: frame.niu },
          { k: 'Suscriptor', v: frame.display_name },
          { k: 'Clase de predio', v: frame.premises_label },
          { k: 'Usos encendidos', v: String(encendidos) },
        ]" :key="campo.k" class="bg-recibo-papel px-4 py-2.5 sm:px-5">
          <dt class="font-mono text-[9px] uppercase tracking-[0.2em] text-recibo-cian">
            {{ campo.k }}
          </dt>
          <!-- Sin recortar: «Conjunto residenci…» no es un dato, y la clase
               de predio es justo lo que explica el tamaño del consumo. -->
          <dd class="mt-0.5 font-mono text-[13px] leading-tight tabular-nums">{{ campo.v }}</dd>
        </div>
      </dl>

      <!-- EL REGISTRO. Es lo que el centro de control discute contigo, y por
           eso ocupa el sitio que ocupa. -->
      <section class="border-b border-dashed border-recibo-sombra px-6 py-5 sm:px-8">
        <p class="flex items-center gap-1.5 font-mono text-[9px] uppercase tracking-[0.28em] text-recibo-cian">
          Lectura del medidor
          <HintTip tip="home.register" placement="bottom" />
        </p>

        <div class="mt-3 grid gap-5 sm:grid-cols-3">
          <div v-for="lectura in readings" :key="lectura.domain">
            <p class="mb-1.5 font-mono text-[11px] font-semibold uppercase tracking-wide">
              {{ DOMAIN_LABELS[lectura.domain] }}
            </p>
            <MeterRegister :value="lectura.total" :unit="lectura.total_unit" />
            <p class="mt-2 font-mono text-[11px] tabular-nums text-recibo-sombra">
              ahora
              <span class="text-recibo-tinta">{{ lectura.instant.toFixed(2) }}</span>
              {{ lectura.unit }}
            </p>
          </div>
        </div>
      </section>

      <!-- Detalle de consumo: la tabla del recibo, con el interruptor en el
           margen. Cada fila dice lo que se lleva por unidad equivalente,
           que es lo que explica por qué un conjunto pesa y una casa no. -->
      <section class="px-6 py-5 sm:px-8">
        <p class="font-mono text-[9px] uppercase tracking-[0.28em] text-recibo-cian">
          Detalle de consumo
        </p>

        <table class="mt-2 w-full border-collapse text-left">
          <thead>
            <tr class="border-b border-recibo-tinta">
              <th class="py-1.5 font-mono text-[9px] font-normal uppercase tracking-[0.16em] text-recibo-sombra">
                Uso
              </th>
              <th class="hidden py-1.5 font-mono text-[9px] font-normal uppercase tracking-[0.16em] text-recibo-sombra sm:table-cell">
                Se lleva
              </th>
              <th class="w-24 py-1.5 text-right font-mono text-[9px] font-normal uppercase tracking-[0.16em] text-recibo-sombra">
                Estado
              </th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="uso in appliances"
              :key="uso.key"
              class="border-b border-recibo-sombra/45 align-top"
              :class="uso.on ? '' : 'opacity-70'"
            >
              <td class="py-2.5 pr-3">
                <p class="flex flex-wrap items-center gap-1.5 font-mono text-[13px]">
                  {{ uso.label }}
                  <!-- Un uso que se lleva dos servicios a la vez merece
                       decirlo: es lo que hace la punta de un barrio. -->
                  <span
                    v-if="uso.services.length > 1"
                    class="rounded-sm border border-recibo-carmin px-1 py-px font-mono text-[8px] uppercase tracking-wider text-recibo-carmin"
                  >
                    {{ uso.services.map((s) => DOMAIN_LABELS[s]).join(' + ') }}
                  </span>
                  <HintTip v-if="uso.services.length > 1" tip="home.dual" placement="bottom" />
                  <HintTip v-if="uso.locked" tip="home.locked" placement="bottom" />
                </p>
                <p class="mt-0.5 text-[11px] leading-snug text-recibo-sombra">{{ uso.hint }}</p>
                <p class="mt-0.5 font-mono text-[10px] tabular-nums text-recibo-cian sm:hidden">
                  {{ uso.draw }}
                </p>
              </td>
              <td class="hidden py-2.5 pr-3 font-mono text-[11px] tabular-nums text-recibo-cian sm:table-cell">
                {{ uso.draw }}
              </td>
              <td class="py-2.5 text-right">
                <span
                  v-if="uso.locked"
                  class="font-mono text-[10px] uppercase tracking-wider text-recibo-sombra"
                >
                  Permanente
                </span>
                <button
                  v-else
                  type="button"
                  role="switch"
                  :aria-checked="uso.on"
                  class="interruptor"
                  :class="uso.on ? 'interruptor--on' : ''"
                  @click="toggle(uso.key, !uso.on)"
                >
                  <span class="interruptor__leva"></span>
                  <span class="sr-only">{{ uso.label }}</span>
                  <span class="interruptor__texto">{{ uso.on ? 'ON' : 'OFF' }}</span>
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </section>

      <!-- El talón. Se separa por la línea de picado, como el de verdad: es
           la parte que llevas a la ventanilla, y lleva el sello del alta. -->
      <footer class="talon px-6 pb-6 pt-5 sm:px-8">
        <div class="flex flex-wrap items-start justify-between gap-4">
          <div class="min-w-0">
            <p class="font-mono text-[9px] uppercase tracking-[0.28em] text-recibo-cian">
              Talón · red de medida
            </p>
            <p class="mt-1 font-mono text-[11px] tabular-nums">
              NIU {{ frame.niu }}
            </p>
            <p class="flex items-center gap-1.5 break-all font-mono text-[10px] text-recibo-sombra">
              {{ frame.topic }}
              <HintTip tip="ami.topic" />
            </p>
            <p class="mt-2 max-w-md text-[11px] leading-snug text-recibo-tinta/80">
              {{ METER_STATE_HINTS[frame.state] }}
            </p>
          </div>

          <!-- El sello. Rotado, porque un sello de caucho no sale recto. -->
          <p
            class="sello shrink-0 font-mono text-sm font-bold uppercase tracking-[0.18em]"
            :class="selloTinta"
          >
            {{ sello }}
          </p>
        </div>
      </footer>
    </article>
  </div>
</template>

<style scoped>
/**
 * La trama del papel.
 *
 * Un recibo de servicios lleva un fondo de seguridad impreso en línea fina.
 * Aquí es lo único que separa el papel de un rectángulo beige, y va tan
 * bajo de contraste que no se ve leyendo: se ve al mirar.
 */
.recibo {
  background-image: repeating-linear-gradient(
    -45deg,
    rgba(27, 31, 36, 0.035) 0px,
    rgba(27, 31, 36, 0.035) 1px,
    transparent 1px,
    transparent 7px
  );
}

/* La línea de picado del talón: guiones cortos y un borde de sombra por
   dentro, que es como se ve un troquel sobre papel. */
.talon {
  border-top: 2px dashed rgba(185, 174, 153, 0.9);
  box-shadow: inset 0 3px 5px -4px rgba(27, 31, 36, 0.4);
}

.sello {
  transform: rotate(-6deg);
  border: 2px solid currentColor;
  border-radius: 3px;
  padding: 0.3rem 0.7rem;
  opacity: 0.85;
}

/* El interruptor. Es de la caja del contador, no de una app: cuerpo
   rectangular, leva que corre y la palabra impresa al lado. */
.interruptor {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
}

.interruptor::before {
  content: '';
  display: block;
  width: 2.1rem;
  height: 1.05rem;
  border: 1.5px solid #1b1f24;
  border-radius: 2px;
  background: #cfc6b4;
  transition: background-color 140ms ease;
}

.interruptor--on::before {
  background: #0e6e8c;
}

.interruptor__leva {
  position: absolute;
  left: 2px;
  width: 0.85rem;
  height: 0.75rem;
  border: 1.5px solid #1b1f24;
  border-radius: 1px;
  background: #f4f0e7;
  transition: transform 140ms cubic-bezier(0.4, 0, 0.2, 1);
}

.interruptor--on .interruptor__leva {
  transform: translateX(1rem);
}

.interruptor__texto {
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 9px;
  letter-spacing: 0.12em;
  color: #6d6455;
}

.interruptor--on .interruptor__texto {
  color: #0e6e8c;
}

.interruptor:focus-visible {
  outline: 2px solid #a4243b;
  outline-offset: 3px;
}

@media (prefers-reduced-motion: reduce) {
  .interruptor::before,
  .interruptor__leva {
    transition: none;
  }
}
</style>
