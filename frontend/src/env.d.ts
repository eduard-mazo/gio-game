/// <reference types="vite/client" />

/**
 * Variables de entorno de Vite que usa la aplicacion.
 *
 * Se declaran para que `import.meta.env.VITE_WS_URL` este tipada y no sea
 * un `any`: es la valvula de escape para apuntar a un backend en otra
 * maquina sin recompilar (ver README).
 */
interface ImportMetaEnv {
  /** URL completa del WebSocket. Si falta, se deduce del origen. */
  readonly VITE_WS_URL?: string
  /** Raiz de la API REST. Si falta, se deduce del origen. */
  readonly VITE_API_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
