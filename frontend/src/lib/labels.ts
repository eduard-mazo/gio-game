/**
 * Nombres visibles de roles y dominios.
 *
 * Son `Record` sobre las uniones del contrato: si el backend añade un rol o
 * un dominio, falta una clave y esto deja de compilar. Es la forma de que
 * no aparezca nunca un `process_operator` sin traducir en pantalla.
 */

import type { Domain, MeterState, Premises, Role } from '../contracts'

export const ROLE_LABELS: Record<Role, string> = {
  process_operator: 'Campo',
  comms_operator: 'Comunicaciones',
  control_center: 'Centro de control',
  consumer: 'Usuario del servicio',
}

export const ROLE_DESCRIPTIONS: Record<Role, string> = {
  process_operator: 'Opera un proceso: válvulas, bombas y alarmas.',
  comms_operator: 'Une el campo con el centro de control por protocolo industrial.',
  control_center: 'Supervisa un proceso y emite órdenes hacia el campo.',
  consumer: 'Vive en el barrio y consume agua, gas y luz. Puede entrar con la partida en marcha.',
}

export const DOMAIN_LABELS: Record<Domain, string> = {
  water: 'Agua',
  gas: 'Gas',
  energy: 'Energía',
}

export const DOMAIN_DESCRIPTIONS: Record<Domain, string> = {
  water: 'Planta potabilizadora',
  gas: 'Estación de regulación',
  energy: 'Subestación eléctrica',
}

/**
 * Comunicaciones es el puente entre los tres dominios, así que no pertenece
 * a ninguno. Los otros dos puestos son uno por dominio.
 */
export const ROLE_NEEDS_DOMAIN: Record<Role, boolean> = {
  process_operator: true,
  comms_operator: false,
  control_center: true,
  // Un usuario consume los tres servicios. Elegirle uno sería mentirle.
  consumer: false,
}

/** Solo el usuario del servicio elige predio; los demás puestos, no. */
export const ROLE_NEEDS_PREMISES: Record<Role, boolean> = {
  process_operator: false,
  comms_operator: false,
  control_center: false,
  consumer: true,
}

export const ROLES: readonly Role[] = [
  'process_operator',
  'comms_operator',
  'control_center',
  'consumer',
]

export const PREMISES: readonly Premises[] = ['vivienda', 'conjunto', 'comercio', 'industria']

export const PREMISES_LABELS: Record<Premises, string> = {
  vivienda: 'Vivienda',
  conjunto: 'Conjunto',
  comercio: 'Comercio',
  industria: 'Industria',
}

/**
 * El expediente de alta de un medidor, en palabras.
 *
 * `rejected` no dice «sin servicio» a propósito: el predio sigue
 * consumiendo exactamente igual. Lo que se le negó fue la medida.
 */
export const METER_STATE_LABELS: Record<MeterState, string> = {
  announced: 'Sin enrutar',
  pending: 'Pendiente de alta',
  authorized: 'Autorizado',
  rejected: 'Sin normalizar',
}

export const METER_STATE_HINTS: Record<MeterState, string> = {
  announced: 'El medidor publica y nadie lo escucha. Falta que comunicaciones lo enrute.',
  pending: 'Ya llega a la cabecera. El centro de control tiene que resolver el alta.',
  authorized: 'Sus lecturas cuentan en el balance de pérdidas.',
  rejected: 'Consume igual, pero sin medida: todo su consumo va a pérdida no técnica.',
}

export const DOMAINS: readonly Domain[] = ['water', 'gas', 'energy']

export function seatLabel(
  role: Role,
  domain: Domain | null | undefined,
  premises?: Premises | null,
): string {
  const base = ROLE_LABELS[role]
  if (domain) return `${base} · ${DOMAIN_LABELS[domain]}`
  if (role === 'consumer' && premises) return `${base} · ${PREMISES_LABELS[premises]}`
  return base
}

/** Agrupa el código en dos bloques: se dicta mejor «ABC 234» que «ABC234». */
export function formatCode(code: string): string {
  return code.length === 6 ? `${code.slice(0, 3)} ${code.slice(3)}` : code
}

/**
 * Cómo de mal está un índice de pérdidas.
 *
 * Los cortes son los de un circuito de distribución real: por debajo del
 * 8 % casi todo es pérdida técnica y no hay a quién llamar; por encima del
 * 20 % hay alguien detrás. Devuelve palabra además de color, porque un
 * número sin criterio no es un indicador — y porque el color no distingue
 * nada por sí solo.
 *
 * Vive aquí y no en un panel porque lo leen dos pantallas —el balance y el
 * mapa— y dos umbrales distintos para lo mismo serían dos verdades.
 */
export function lossVerdict(index: number): { word: string; tone: string } {
  if (index < 8) return { word: 'En rango', tone: 'text-signal-ok' }
  if (index < 20) return { word: 'Fuera de rango', tone: 'text-signal-warn' }
  return { word: 'Circuito perdido', tone: 'text-signal-alert' }
}
