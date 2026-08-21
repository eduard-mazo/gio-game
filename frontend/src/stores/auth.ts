/**
 * Estado de identidad.
 *
 * El token de acceso vive **solo aqui, en memoria**. No se escribe en
 * localStorage ni en sessionStorage a proposito: cualquier XSS podria
 * leerlo de ahi, y un token persistido es un token robable en frio. Lo que
 * sobrevive a una recarga es la cookie httpOnly de refresco, que JavaScript
 * no puede leer; al arrancar se canjea una vez y se recupera la sesion.
 */

import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { apiFetch, ApiRequestError, configureAuth } from '../api/client'
import type { AuthSession, LoginRequest, RegisterRequest, UserProfile } from '../contracts'

/** Margen con el que se renueva antes de caducar, en segundos. */
const RENEW_MARGIN_SECONDS = 60

export const useAuthStore = defineStore('auth', () => {
  const user = ref<UserProfile | null>(null)
  const accessToken = ref<string | null>(null)
  /** False hasta que el intento de recuperar sesion al arrancar termina. */
  const ready = ref(false)

  let renewTimer: ReturnType<typeof setTimeout> | undefined
  // Varias peticiones pueden chocar con un 401 a la vez; todas deben
  // esperar a la misma renovacion en lugar de disparar una cada una.
  let inFlight: Promise<boolean> | null = null

  const isAuthenticated = computed(() => user.value !== null && accessToken.value !== null)

  function scheduleRenew(expiresIn: number): void {
    clearTimeout(renewTimer)
    const delay = Math.max(30, expiresIn - RENEW_MARGIN_SECONDS) * 1000
    renewTimer = setTimeout(() => void refresh(), delay)
  }

  function adopt(session: AuthSession): void {
    user.value = session.user
    accessToken.value = session.access_token
    scheduleRenew(session.expires_in)
  }

  function clear(): void {
    clearTimeout(renewTimer)
    user.value = null
    accessToken.value = null
  }

  async function register(payload: RegisterRequest): Promise<void> {
    adopt(
      await apiFetch<AuthSession>('/api/auth/register', {
        method: 'POST',
        body: JSON.stringify(payload),
      }),
    )
  }

  async function login(payload: LoginRequest): Promise<void> {
    adopt(
      await apiFetch<AuthSession>('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify(payload),
      }),
    )
  }

  /** Canjea la cookie por un token nuevo. False si ya no hay sesion. */
  async function refresh(): Promise<boolean> {
    inFlight ??= (async () => {
      try {
        adopt(await apiFetch<AuthSession>('/api/auth/refresh', { method: 'POST' }))
        return true
      } catch (error) {
        // Un 401 aqui es lo normal: no habia sesion, o el servidor detecto
        // un uso duplicado y tumbo la familia. Cualquier otro fallo (red,
        // backend caido) no debe borrar la sesion que ya tuvieramos.
        if (error instanceof ApiRequestError && error.isUnauthorized) clear()
        return false
      } finally {
        inFlight = null
      }
    })()
    return inFlight
  }

  async function logout(): Promise<void> {
    try {
      await apiFetch<void>('/api/auth/logout', { method: 'POST' })
    } finally {
      // Pase lo que pase por el cable, aqui se cierra la sesion.
      clear()
    }
  }

  /** Un unico intento de recuperar sesion al cargar la pagina en frio. */
  async function bootstrap(): Promise<void> {
    await refresh()
    ready.value = true
  }

  configureAuth({
    getToken: () => accessToken.value,
    refresh,
    onSessionLost: clear,
  })

  return {
    user,
    accessToken,
    ready,
    isAuthenticated,
    register,
    login,
    logout,
    refresh,
    bootstrap,
  }
})
