import { createApp } from 'vue'
import { createPinia } from 'pinia'

import App from './App.vue'
import { router } from './router'
import './style.css'

// El intento de recuperar sesion no se hace aqui sino en la guarda del
// router, que lo espera antes de resolver la primera navegacion. Asi no se
// llega a pintar la pantalla de acceso a quien ya tenia sesion, y de paso
// se evita un `await` de nivel superior, que obligaria a subir el objetivo
// de compilacion solo por esta linea.
createApp(App).use(createPinia()).use(router).mount('#app')
