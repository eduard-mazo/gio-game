<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'

import AuthShell from '../components/AuthShell.vue'
import FormField from '../components/FormField.vue'
import { ApiRequestError } from '../api/client'
import { useAuthStore } from '../stores/auth'

/** Debe coincidir con `RegisterRequest.password` en backend/contracts.py. */
const MIN_PASSWORD = 10

const auth = useAuthStore()
const router = useRouter()

const displayName = ref('')
const email = ref('')
const password = ref('')
const error = ref<string | null>(null)
const busy = ref(false)

// Validacion local solo para adelantar el aviso: la que cuenta es la del
// servidor, y este formulario se envia igual aunque aqui no se comprobara.
const passwordError = computed(() =>
  password.value.length > 0 && password.value.length < MIN_PASSWORD
    ? `Faltan ${MIN_PASSWORD - password.value.length} caracteres`
    : null,
)

async function submit(): Promise<void> {
  error.value = null
  busy.value = true
  try {
    await auth.register({
      email: email.value,
      display_name: displayName.value,
      password: password.value,
    })
    await router.push({ name: 'lobby' })
  } catch (exc) {
    error.value =
      exc instanceof ApiRequestError
        ? exc.message
        : 'No se pudo contactar con el servidor. Comprueba que el backend esta arrancado.'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <AuthShell title="Crear cuenta" subtitle="Un operario, una cuenta.">
    <form class="mt-5 flex flex-col gap-4" novalidate @submit.prevent="submit">
      <FormField
        id="display-name"
        v-model="displayName"
        label="Nombre"
        autocomplete="name"
        hint="Como te veran el resto de operarios"
        required
      />

      <FormField
        id="email"
        v-model="email"
        label="Correo"
        type="email"
        autocomplete="username"
        required
      />

      <FormField
        id="password"
        v-model="password"
        label="Contrasena"
        type="password"
        autocomplete="new-password"
        :hint="`Minimo ${MIN_PASSWORD} caracteres. La longitud importa mas que los simbolos.`"
        :error="passwordError"
        required
      />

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
        :disabled="busy"
        class="mt-1 rounded border border-signal-ok/60 bg-signal-ok/15 px-4 py-2.5 font-mono text-xs font-semibold uppercase tracking-wider text-signal-ok transition-all duration-150 hover:bg-signal-ok/25 active:translate-y-px focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data disabled:cursor-not-allowed disabled:border-slate-700 disabled:bg-panel-700 disabled:text-slate-600"
      >
        {{ busy ? 'Creando…' : 'Crear cuenta' }}
      </button>
    </form>

    <template #footer>
      ¿Ya tienes cuenta?
      <RouterLink
        :to="{ name: 'login' }"
        class="text-signal-data hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
      >
        Entrar
      </RouterLink>
    </template>
  </AuthShell>
</template>
