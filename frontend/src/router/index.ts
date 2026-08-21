/**
 * Rutas y guardas.
 *
 * Las guardas son **comodidad**, no seguridad: evitan enseñar una pantalla
 * vacia a quien no ha entrado. La autorizacion de verdad la hace el
 * servidor en cada peticion, y seguiria haciendola aunque alguien desactive
 * esto desde la consola del navegador.
 */

import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

import { useAuthStore } from '../stores/auth'

declare module 'vue-router' {
  interface RouteMeta {
    /** Exige sesion iniciada. */
    requiresAuth?: boolean
    /** Solo para quien NO ha entrado (acceso y alta). */
    guestOnly?: boolean
  }
}

const routes: RouteRecordRaw[] = [
  {
    path: '/',
    name: 'lobby',
    component: () => import('../views/LobbyView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/session/:code',
    name: 'session',
    component: () => import('../views/SessionRoomView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/session/:code/debrief',
    name: 'debrief',
    component: () => import('../views/DebriefView.vue'),
    meta: { requiresAuth: true },
  },
  {
    // Modo individual: la planta sin partida, que es lo que habia antes de
    // que el sistema fuese multijugador. Se conserva para trastear.
    path: '/plant',
    name: 'plant',
    component: () => import('../views/PlantView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/login',
    name: 'login',
    component: () => import('../views/LoginView.vue'),
    meta: { guestOnly: true },
  },
  {
    path: '/register',
    name: 'register',
    component: () => import('../views/RegisterView.vue'),
    meta: { guestOnly: true },
  },
  // Cualquier otra cosa vuelve al vestibulo, que a su vez exige sesion.
  { path: '/:pathMatch(.*)*', redirect: { name: 'lobby' } },
]

export const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()

  // Una carga en frio directa sobre una ruta protegida llega antes de que
  // el intento de recuperar sesion haya terminado. Hay que esperarlo, o
  // rebotariamos a /login a alguien que si tiene sesion.
  if (!auth.ready) await auth.bootstrap()

  if (to.meta.requiresAuth && !auth.isAuthenticated) {
    // `next` recuerda a donde iba, para devolverle ahi tras entrar.
    return { name: 'login', query: to.fullPath === '/' ? {} : { next: to.fullPath } }
  }

  if (to.meta.guestOnly && auth.isAuthenticated) {
    return { name: 'lobby' }
  }

  return true
})
