/**
 * Cliente HTTP de la API.
 *
 * Dos responsabilidades, y solo dos: adjuntar el token de acceso y, si el
 * servidor responde 401, intentar **una** renovacion silenciosa y repetir
 * la peticion. Si la renovacion tambien falla, se rinde y avisa: reintentar
 * en bucle contra una sesion muerta solo genera ruido.
 *
 * No importa la tienda de Pinia a proposito: la tienda se registra aqui con
 * `configureAuth`, y asi no hay dependencia circular entre ambas.
 */

import type { ApiError } from '../contracts'

/**
 * Raiz de la API.
 *
 * En desarrollo la SPA vive en :5173 y el backend en :8000. Compilada y
 * embebida se sirve desde el propio backend, asi que la cadena vacia
 * (mismo origen) es la respuesta correcta.
 */
export const API_BASE =
  import.meta.env.VITE_API_URL ??
  (import.meta.env.DEV ? `${location.protocol}//${location.hostname}:8000` : '')

/** Error de la API con el codigo de estado a la vista. */
export class ApiRequestError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiRequestError'
    this.status = status
  }

  /** True si el fallo es "no estas identificado", no "algo se rompio". */
  get isUnauthorized(): boolean {
    return this.status === 401
  }
}

interface AuthBridge {
  /** Token de acceso vigente, o null si no hay sesion. */
  getToken: () => string | null
  /** Intenta renovar. Devuelve true si ahora hay un token nuevo. */
  refresh: () => Promise<boolean>
  /** Se llama cuando la sesion es irrecuperable. */
  onSessionLost: () => void
}

let bridge: AuthBridge | null = null

export function configureAuth(value: AuthBridge): void {
  bridge = value
}

/** Rutas que no deben disparar la renovacion: son la renovacion misma. */
const NO_RETRY = ['/api/auth/refresh', '/api/auth/login', '/api/auth/register']

async function readError(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as ApiError | { detail?: unknown }
    const { detail } = body as { detail?: unknown }
    if (typeof detail === 'string') return detail
    // FastAPI devuelve una lista de errores en los 422 de validacion.
    if (Array.isArray(detail)) {
      const first = detail[0] as { msg?: string } | undefined
      if (first?.msg) return first.msg
    }
  } catch {
    /* respuesta sin cuerpo JSON */
  }
  return `Error ${response.status}`
}

async function send(path: string, init: RequestInit, token: string | null): Promise<Response> {
  const headers = new Headers(init.headers)
  if (init.body !== undefined) headers.set('Content-Type', 'application/json')
  if (token) headers.set('Authorization', `Bearer ${token}`)

  return fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    // Imprescindible: la cookie de refresco es httpOnly y en desarrollo
    // viaja entre origenes distintos (:5173 -> :8000).
    credentials: 'include',
  })
}

/**
 * Llama a la API y devuelve el cuerpo ya tipado.
 *
 * @throws ApiRequestError con el mensaje que envio el servidor.
 */
export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response = await send(path, init, bridge?.getToken() ?? null)

  // Un 401 en una peticion normal suele ser un token de acceso caducado:
  // se renueva con la cookie y se repite una sola vez.
  if (response.status === 401 && bridge && !NO_RETRY.includes(path)) {
    const renewed = await bridge.refresh()
    if (!renewed) {
      bridge.onSessionLost()
      throw new ApiRequestError(401, 'Sesion caducada, vuelve a entrar')
    }
    response = await send(path, init, bridge.getToken())
  }

  if (!response.ok) {
    throw new ApiRequestError(response.status, await readError(response))
  }

  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}
