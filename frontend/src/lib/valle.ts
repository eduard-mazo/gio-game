/**
 * De grados a pantalla: la proyección del valle.
 *
 * El servidor manda coordenadas —latitud y longitud de verdad— y no rutas
 * ya dibujadas. Todo lo que las convierte en píxeles está en este fichero,
 * y esa concentración es deliberada: es la costura por la que se cambia el
 * mapa entero sin tocar el resto. Otra proyección, otro encuadre, o un
 * mapa de teselas por debajo, se meten aquí.
 *
 * Se usa Mercator y no una regla de tres sobre la latitud. A seis grados
 * del ecuador la diferencia entre las dos es de fracciones de píxel y
 * nadie la vería; se hace igual porque es la proyección en la que trabajan
 * los mapas web, y el día que alguien quiera poner uno debajo, las dos
 * capas ya cuadran sin corregir nada.
 */
import type { GeoPoint, ValleyMap } from '../contracts'

export interface Pixel {
  x: number
  y: number
}

/** Ordenada de Mercator, en radianes. */
function merc(lat: number): number {
  return Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360))
}

/**
 * El lienzo del plano.
 *
 * El alto no se elige: sale del ancho y de la forma del encuadre. Un valle
 * estirado para llenar el hueco que le tocaba en la pantalla dejaría de
 * poder medirse, y este mapa lleva escala gráfica.
 */
export function canvas(map: ValleyMap, width = 1000): { width: number; height: number } {
  const spanX = ((map.east - map.west) * Math.PI) / 180
  const spanY = merc(map.north) - merc(map.south)
  return { width, height: Math.round((width * spanY) / spanX) }
}

export type Projector = (p: GeoPoint) => Pixel

export function projector(map: ValleyMap, width = 1000): Projector {
  const { height } = canvas(map, width)
  const x0 = map.west
  const spanX = map.east - map.west
  const y0 = merc(map.north)
  const spanY = y0 - merc(map.south)
  return (p) => ({
    x: ((p.lon - x0) / spanX) * width,
    y: ((y0 - merc(p.lat)) / spanY) * height,
  })
}

/** Un polígono cerrado, listo para el atributo `d` de un `<path>`. */
export function ring(points: readonly GeoPoint[], to: Projector): string {
  return polyline(points, to) + ' Z'
}

/** Una polilínea abierta. */
export function polyline(points: readonly GeoPoint[], to: Projector): string {
  return points
    .map((p, i) => {
      const { x, y } = to(p)
      return `${i === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`
    })
    .join(' ')
}

/** El punto del río que le queda a la altura de otro. */
export function onRiver(lat: number, river: readonly GeoPoint[]): GeoPoint | null {
  if (river.length === 0) return null
  return river.reduce((best, p) => (Math.abs(p.lat - lat) < Math.abs(best.lat - lat) ? p : best))
}

/**
 * De qué lado del río cae un punto. −1 al occidente, +1 al oriente.
 *
 * Con el valle inclinado como está, comparar contra el centro del encuadre
 * daría el lado equivocado en el norte y en el sur. El río es la referencia
 * de todo lo demás en este mapa, y también de esto.
 */
export function riverSide(p: GeoPoint, river: readonly GeoPoint[]): -1 | 1 {
  const anchor = onRiver(p.lat, river)
  return anchor && p.lon < anchor.lon ? -1 : 1
}

/**
 * El trazo de una acometida: de la planta al barrio, siguiendo el valle.
 *
 * Diecisiete rectas saliendo del mismo punto son una estrella, y una
 * estrella no se parece a una red de distribución. La curva se apoya en el
 * punto del río que le queda a la altura **del barrio**, no a media altura:
 * así el trazo baja por el valle hasta llegar a donde va y solo entonces
 * sale a buscarlo, que es por donde va la red de verdad — y de paso las
 * diecisiete se separan en vez de salir en abanico desde el mismo sitio.
 */
export function ribbon(from: GeoPoint, to: GeoPoint, river: readonly GeoPoint[], project: Projector): string {
  const a = project(from)
  const b = project(to)
  const anchor = onRiver(to.lat, river)
  if (!anchor) return `M${a.x.toFixed(1)},${a.y.toFixed(1)} L${b.x.toFixed(1)},${b.y.toFixed(1)}`
  const c = project(anchor)
  return `M${a.x.toFixed(1)},${a.y.toFixed(1)} Q${c.x.toFixed(1)},${c.y.toFixed(1)} ${b.x.toFixed(1)},${b.y.toFixed(1)}`
}

/** Kilómetros por grado de latitud. Para la escala gráfica. */
const KM_PER_DEGREE = 110.57

/**
 * La escala gráfica: cuántos píxeles mide una distancia redonda.
 *
 * Se queda con el mayor tramo redondo —1, 2, 5, 10 km— que no pase de la
 * cuarta parte del ancho. Una escala que ocupa media pantalla estorba, y
 * una de 3,7 km no la usa nadie.
 */
export function scaleBar(map: ValleyMap, width = 1000): { km: number; px: number } {
  const { height } = canvas(map, width)
  const pxPerKm = height / ((map.north - map.south) * KM_PER_DEGREE)
  const candidates = [10, 5, 2, 1]
  const km = candidates.find((k) => k * pxPerKm <= width / 4) ?? 1
  return { km, px: km * pxPerKm }
}
