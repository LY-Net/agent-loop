import { computed, reactive } from 'vue'

import { adminApi } from '@/api/admin'
import { TOKEN_KEY } from '@/api/client'

const state = reactive({
  checked: false,
  authenticated: false,
  authEnabled: false,
  role: 'super_admin' as 'super_admin',
  environment: '',
})

async function checkSession(): Promise<boolean> {
  try {
    const session = await adminApi.session()
    state.authenticated = session.authenticated
    state.authEnabled = session.auth_enabled
    state.role = session.role
    state.environment = session.environment
    return true
  } catch {
    state.authenticated = false
    state.authEnabled = true
    return false
  } finally {
    state.checked = true
  }
}

export const auth = {
  state,
  isAuthenticated: computed(() => state.authenticated),
  async initialize() {
    if (!state.checked) await checkSession()
    return state.authenticated
  },
  async login(token: string) {
    sessionStorage.setItem(TOKEN_KEY, token.trim())
    const success = await checkSession()
    if (!success) sessionStorage.removeItem(TOKEN_KEY)
    return success
  },
  logout() {
    sessionStorage.removeItem(TOKEN_KEY)
    state.authenticated = false
    state.checked = false
  },
}
