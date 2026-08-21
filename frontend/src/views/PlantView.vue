<script setup lang="ts">
import { useRouter } from 'vue-router'

import GameCanvas from '../components/GameCanvas.vue'
import IndustrialDashboard from '../components/IndustrialDashboard.vue'
import { useSensorSocket } from '../composables/useSensorSocket'
import { useAuthStore } from '../stores/auth'

// Una unica conexion WebSocket para toda la vista: el juego y el dashboard
// leen del mismo flujo de telemetria y comparten el mando de la valvula.
const { status, telemetry, history, log, url, toggleValve } = useSensorSocket({ historySize: 60 })

const auth = useAuthStore()
const router = useRouter()

async function signOut(): Promise<void> {
  await auth.logout()
  await router.push({ name: 'login' })
}

/** Iniciales para el distintivo del operario. */
function initials(name: string): string {
  return name
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part.charAt(0).toUpperCase())
    .join('')
}
</script>

<template>
  <div class="flex h-screen flex-col bg-panel-900">
    <!-- Barra superior -->
    <nav
      class="flex shrink-0 items-center justify-between gap-4 border-b border-slate-800 bg-panel-800 px-5 py-2.5"
    >
      <div class="flex items-center gap-3">
        <div class="flex h-7 w-7 items-center justify-center rounded bg-signal-data/15">
          <span class="font-mono text-xs font-bold text-signal-data">IR</span>
        </div>
        <div>
          <h1 class="font-mono text-sm font-semibold tracking-wide text-slate-100">
            INDUSTRIAL RPG SYSTEM
          </h1>
          <p class="font-mono text-[10px] uppercase tracking-[0.2em] text-slate-500">
            Modo individual · Sector A
          </p>
        </div>
      </div>

      <div class="flex items-center gap-4">
        <div class="hidden items-center gap-5 font-mono text-[10px] text-slate-500 xl:flex">
          <span>FastAPI · {{ url }}</span>
          <span class="text-slate-700">|</span>
          <span>Vue 3 · Phaser 3 · Tailwind</span>
        </div>

        <RouterLink
          :to="{ name: 'lobby' }"
          class="rounded border border-slate-700 px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider text-slate-400 transition-colors hover:border-signal-data/50 hover:text-slate-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
        >
          Vestíbulo
        </RouterLink>

        <!-- Operario identificado -->
        <div v-if="auth.user" class="flex items-center gap-2.5 border-l border-slate-700 pl-4">
          <span
            class="flex h-7 w-7 items-center justify-center rounded-full border border-signal-ok/40 bg-signal-ok/10 font-mono text-[10px] font-bold text-signal-ok"
            aria-hidden="true"
          >
            {{ initials(auth.user.display_name) }}
          </span>
          <div class="hidden leading-tight sm:block">
            <p class="font-mono text-[11px] text-slate-200">{{ auth.user.display_name }}</p>
            <p class="font-mono text-[9px] text-slate-500">{{ auth.user.email }}</p>
          </div>
          <button
            type="button"
            class="rounded border border-slate-700 px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider text-slate-400 transition-colors hover:border-signal-alert/50 hover:text-signal-alert focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
            @click="signOut"
          >
            Salir
          </button>
        </div>
      </div>
    </nav>

    <!--
      Cuerpo: juego a la izquierda, telemetria a la derecha.

      En una columna (movil) las filas se dimensionan por contenido y la
      pagina hace scroll: con el reparto a partes iguales que hay por
      defecto, el visor se quedaba en 389 px de los 505 que ocupa, y la
      tarjeta recortaba tanto su barra de estado como el mando tactil.
      A partir de `lg` vuelve el reparto a pantalla completa.
    -->
    <main
      class="grid flex-1 grid-cols-1 content-start gap-4 p-4 lg:min-h-0 lg:grid-cols-[minmax(0,1fr)_400px] lg:content-stretch"
    >
      <GameCanvas :telemetry="telemetry" @toggle-valve="toggleValve" />
      <IndustrialDashboard
        :telemetry="telemetry"
        :history="history"
        :log="log"
        :status="status"
        @toggle-valve="toggleValve"
      />
    </main>
  </div>
</template>
