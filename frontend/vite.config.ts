import os from 'node:os'

import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

/**
 * Por qué nombre se admite entrar al servidor de desarrollo.
 *
 * Vite responde «Blocked request. This host is not allowed» a cualquier
 * cabecera `Host` que no reconozca, y no es una molestia gratuita: sin esa
 * comprobación, una página cualquiera puede resolver su propio dominio a tu
 * máquina y leer tu servidor de desarrollo desde el navegador. Aquí eso
 * incluye el proxy `/api`, así que no se quedaría en mirar el código fuente.
 *
 * Las direcciones IP no pasan por el filtro, por eso `http://192.168.1.11:5173`
 * funciona y `http://devops:5173` no. Lo que hay que abrir son los NOMBRES:
 *
 *   el de esta máquina    lo que teclea quien entra por el nombre corto de la
 *                         red local o por Tailscale con MagicDNS
 *   `.ts.net`             el dominio de Tailscale y todo lo que cuelga de él
 *   `DEV_HOSTS`           cualquier otro, separados por comas
 *
 * No se pone `true` —que abriría el servidor a cualquier nombre— porque eso
 * es exactamente lo que la comprobación existe para impedir, y el punto tres
 * ya cubre el caso raro sin dejar la puerta abierta para siempre.
 */
const machine = os.hostname()
const allowedHosts = [
  machine,
  machine.split('.')[0]!,
  '.ts.net',
  ...(process.env.DEV_HOSTS?.split(',') ?? []),
]
  .map((host) => host.trim())
  .filter((host, i, all) => host !== '' && all.indexOf(host) === i)

export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5173,
    allowedHosts,
    // El backend FastAPI corre en :8000. El WebSocket se conecta directo
    // (ver useSensorSocket), pero dejamos el proxy para las rutas REST.
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
      '/ws': {
        target: 'ws://localhost:8000',
        ws: true,
      },
    },
  },
})
