<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import SeatPicker from '../components/SeatPicker.vue'
import { ApiRequestError } from '../api/client'
import type { Domain, Premises, Role } from '../contracts'
import { useAuthStore } from '../stores/auth'
import { useSessionStore } from '../stores/session'

const auth = useAuthStore()
const session = useSessionStore()
const router = useRouter()

type Tab = 'join' | 'create'
const tab = ref<Tab>('join')

const joinCode = ref('')
const scenario = ref('')

// Los escenarios se leen del disco del servidor: añadir un ejercicio no
// exige desplegar nada.
onMounted(() => {
  void session.loadScenarios().catch(() => {})
  // El catálogo de acometidas trae los factores de coincidencia, que son lo
  // que hace que elegir predio sea una decisión y no un adorno.
  void session.loadPremisesCatalogue().catch(() => {})
})
const role = ref<Role>('process_operator')
const domain = ref<Domain | null>('water')
const premises = ref<Premises | null>(null)
const error = ref<string | null>(null)
const busy = ref(false)

async function run(action: () => Promise<{ join_code: string }>): Promise<void> {
  error.value = null
  busy.value = true
  try {
    const created = await action()
    await router.push({ name: 'session', params: { code: created.join_code } })
  } catch (exc) {
    error.value =
      exc instanceof ApiRequestError
        ? exc.message
        : 'No se pudo contactar con el servidor.'
  } finally {
    busy.value = false
  }
}

const createSession = () =>
  run(() =>
    session.create({
      role: role.value,
      domain: domain.value,
      scenario: scenario.value || null,
      premises: premises.value,
    }),
  )
const joinSession = () =>
  run(() =>
    session.join({
      join_code: joinCode.value,
      role: role.value,
      domain: domain.value,
      premises: premises.value,
    }),
  )

async function signOut(): Promise<void> {
  session.reset()
  await auth.logout()
  await router.push({ name: 'login' })
}
</script>

<template>
  <div class="flex min-h-screen flex-col bg-panel-900">
    <nav
      class="flex shrink-0 items-center justify-between border-b border-slate-800 bg-panel-800 px-5 py-2.5"
    >
      <div class="flex items-center gap-3">
        <div class="flex h-7 w-7 items-center justify-center rounded bg-signal-data/15">
          <span class="font-mono text-xs font-bold text-signal-data">IR</span>
        </div>
        <div>
          <h1 class="font-mono text-sm font-semibold tracking-wide text-slate-100">
            INDUSTRIAL RPG SYSTEM
          </h1>
          <p class="ind-label mt-0.5">Vestíbulo</p>
        </div>
      </div>

      <div class="flex items-center gap-3">
        <p v-if="auth.user" class="hidden font-mono text-[11px] text-slate-400 sm:block">
          {{ auth.user.display_name }}
        </p>
        <button
          type="button"
          class="rounded border border-slate-700 px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider text-slate-400 transition-colors hover:border-signal-alert/50 hover:text-signal-alert focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
          @click="signOut"
        >
          Salir
        </button>
      </div>
    </nav>

    <main class="flex flex-1 items-start justify-center px-4 py-10">
      <div class="w-full max-w-[460px]">
        <section class="ind-card overflow-hidden">
          <!-- Pestañas: unirse primero, que es lo que hará la mayoría -->
          <div class="flex border-b border-slate-700/60">
            <button
              v-for="option in (['join', 'create'] as Tab[])"
              :key="option"
              type="button"
              class="flex-1 px-4 py-3 font-mono text-xs uppercase tracking-wider transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-signal-data"
              :class="
                tab === option
                  ? 'border-b-2 border-signal-data bg-panel-700/40 text-slate-100'
                  : 'text-slate-500 hover:text-slate-300'
              "
              @click="tab = option"
            >
              {{ option === 'join' ? 'Unirse' : 'Crear partida' }}
            </button>
          </div>

          <div class="p-6">
            <p class="mb-5 text-xs text-slate-500">
              {{
                tab === 'join'
                  ? 'Pide el código a quien haya creado la partida.'
                  : 'Se genera un código de seis caracteres para repartir al equipo.'
              }}
            </p>

            <form class="flex flex-col gap-5" novalidate @submit.prevent="tab === 'join' ? joinSession() : createSession()">
              <div v-if="tab === 'join'" class="flex flex-col gap-1.5">
                <label for="join-code" class="ind-label">Código de la partida</label>
                <input
                  id="join-code"
                  v-model="joinCode"
                  autocomplete="off"
                  autocapitalize="characters"
                  spellcheck="false"
                  placeholder="ABC 234"
                  maxlength="7"
                  required
                  class="rounded border border-slate-700 bg-panel-900 px-3 py-2.5 text-center font-mono text-xl uppercase tracking-[0.35em] text-slate-100 placeholder:tracking-[0.35em] placeholder:text-slate-700 focus:border-signal-data/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
                />
              </div>

              <SeatPicker
                v-model:role="role"
                v-model:domain="domain"
                v-model:premises="premises"
                :premises-catalogue="session.premisesCatalogue"
              />

              <!--
                Los tres puestos industriales se ocupan antes de empezar. El
                de usuario, no: una acometida se conecta cuando se conecta, y
                todo el descubrimiento de la red de medida existe porque
                llega sin avisar. Decirlo aquí evita el «me dice que ya
                empezó» de quien llega tarde y no sabe que tiene sitio.
              -->
              <p
                v-if="tab === 'join' && role === 'consumer'"
                class="rounded border border-signal-data/30 bg-signal-data/5 px-3 py-2 text-[11px] leading-relaxed text-slate-400"
              >
                Este puesto entra también con la partida en marcha. Tu medidor se anuncia al
                llegar; comunicaciones lo enruta y el centro de control decide si te da de alta.
              </p>

              <!-- Guion del ejercicio, solo al crear -->
              <div v-if="tab === 'create'" class="flex flex-col gap-1.5">
                <label for="scenario" class="ind-label">Escenario</label>
                <select
                  id="scenario"
                  v-model="scenario"
                  class="rounded border border-slate-700 bg-panel-900 px-3 py-2 font-mono text-sm text-slate-100 focus:border-signal-data/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
                >
                  <option value="">Sin guion — partida libre</option>
                  <option v-for="s in session.scenarioCatalogue" :key="s.key" :value="s.key">
                    {{ s.name }}
                  </option>
                </select>
                <p
                  v-if="session.scenarioCatalogue.find((s) => s.key === scenario)"
                  class="text-[11px] leading-relaxed text-slate-500"
                >
                  {{ session.scenarioCatalogue.find((s) => s.key === scenario)?.summary }}
                </p>
              </div>

              <p
                v-if="error"
                role="alert"
                class="flex items-start gap-2 rounded border border-signal-alert/50 bg-signal-alert/10 px-3 py-2 font-mono text-[11px] text-signal-alert"
              >
                <svg width="12" height="12" viewBox="0 0 12 12" class="mt-0.5 shrink-0" aria-hidden="true">
                  <path
                    d="M6 1 11.2 10.5H0.8z M6 4.5v2.6 M6 8.6v0.9"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="1.3"
                    stroke-linejoin="round"
                  />
                </svg>
                {{ error }}
              </p>

              <button
                type="submit"
                :disabled="busy || (tab === 'join' && joinCode.trim().length < 6)"
                class="rounded border border-signal-ok/60 bg-signal-ok/15 px-4 py-2.5 font-mono text-xs font-semibold uppercase tracking-wider text-signal-ok transition-all duration-150 hover:bg-signal-ok/25 active:translate-y-px focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data disabled:cursor-not-allowed disabled:border-slate-700 disabled:bg-panel-700 disabled:text-slate-600"
              >
                {{ busy ? 'Un momento…' : tab === 'join' ? 'Unirse a la partida' : 'Crear partida' }}
              </button>
            </form>
          </div>
        </section>

        <p class="mt-5 text-center font-mono text-[10px] text-slate-600">
          ¿Solo quieres trastear con la planta?
          <RouterLink
            :to="{ name: 'plant' }"
            class="text-signal-data hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
          >
            Modo individual
          </RouterLink>
        </p>
      </div>
    </main>
  </div>
</template>
