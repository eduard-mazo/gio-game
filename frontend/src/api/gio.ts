/**
 * Cliente de GIO — Gestor de Informacion Operativa.
 *
 * Una funcion por operacion y nada mas: la pantalla decide cuando llamar,
 * este fichero solo sabe la direccion y el tipo de vuelta. Sin cache ni
 * tienda de estado, porque una consulta historica se pide cuando se pide y
 * cachearla seria enseñar datos viejos justo en la pantalla cuyo trabajo es
 * decir cuando pasaron las cosas.
 */

import { apiFetch, API_BASE } from './client'
import type { GioApi, GioApiSpec, GioQuery, GioQueryResult, GioSignal, GioStats } from '../contracts'

/** Catalogo de senales, con el resumen de cada una. */
export function listSignals(params: {
  b1?: string
  b2?: string
  buscar?: string
  limite?: number
} = {}): Promise<GioSignal[]> {
  const query = new URLSearchParams()
  if (params.b1) query.set('b1', params.b1)
  if (params.b2) query.set('b2', params.b2)
  if (params.buscar) query.set('buscar', params.buscar)
  query.set('limite', String(params.limite ?? 300))
  return apiFetch<GioSignal[]>(`/api/gio/senales?${query}`)
}

/** Salud del historiador: cuantas senales, cuantas filas y con que retraso. */
export function stats(): Promise<GioStats> {
  return apiFetch<GioStats>('/api/gio/estado')
}

/** Consulta historica. POST porque la seleccion de senales es una lista. */
export function query(body: GioQuery): Promise<GioQueryResult> {
  return apiFetch<GioQueryResult>('/api/gio/consulta', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

/** Las APIs publicadas por quien pregunta. */
export function listApis(): Promise<GioApi[]> {
  return apiFetch<GioApi[]>('/api/gio/apis')
}

export function publishApi(spec: GioApiSpec): Promise<GioApi> {
  return apiFetch<GioApi>('/api/gio/apis', { method: 'POST', body: JSON.stringify(spec) })
}

export function revokeApi(slug: string): Promise<void> {
  return apiFetch<void>(`/api/gio/apis/${encodeURIComponent(slug)}`, { method: 'DELETE' })
}

/**
 * La orden `curl` equivalente, lista para pegar.
 *
 * Es la mitad del componente: publicar una API y no poder enseñar como se
 * llama la deja en una fila de una tabla. `API_BASE` esta vacio cuando la
 * SPA se sirve del propio backend, y entonces la direccion absoluta la pone
 * el navegador.
 */
export function curlFor(api: GioApi): string {
  const url = api.url || `${API_BASE || location.origin}/api/gio/v1/${api.slug}`
  return api.publico
    ? `curl '${url}'`
    : `curl -H 'Authorization: Bearer ${api.token}' '${url}'`
}
