import axios, { type AxiosInstance, type AxiosResponse, type InternalAxiosRequestConfig } from 'axios'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { setupMock } from '@/mock'

declare module 'axios' {
  export interface AxiosRequestConfig {
    /** 跳过 401 自动刷新（用于登出等场景，token 过期也直接失败，不阻塞） */
    __skipAuthRefresh?: boolean
    /** 已用新 token 重试过一次，避免死循环 */
    __retried?: boolean
  }
}

const BASE_URL = import.meta.env.VITE_API_BASE || '/api/v2'
const USE_MOCK = import.meta.env.VITE_USE_MOCK === 'true'

// 创建 axios 实例
const service: AxiosInstance = axios.create({
  baseURL: BASE_URL,
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json'
  }
})

// 刷新 token 专用的裸实例：不挂业务拦截器。
// 否则刷新请求本身返回 40101 时会再次被响应拦截器捕获，形成死锁。
const refreshClient: AxiosInstance = axios.create({
  baseURL: BASE_URL,
  timeout: 15000,
  headers: {
    'Content-Type': 'application/json'
  }
})

// 启用 Mock
if (USE_MOCK) {
  setupMock(service)
}

// 刷新等待队列：同时保存成功与失败回调，刷新失败时统一 reject，避免永久 pending
interface RefreshWaiter {
  resolve: (token: string) => void
  reject: (error: Error) => void
}

let isRefreshing = false
let waiters: RefreshWaiter[] = []
let isRedirecting = false

function flushWaiters(token: string | null) {
  const list = waiters
  waiters = []
  list.forEach(w => {
    if (token) {
      w.resolve(token)
    } else {
      w.reject(new Error('登录已过期，请重新登录'))
    }
  })
}

// 统一跳转登录页（防重入，保留 redirect）
function redirectToLogin() {
  if (isRedirecting) return
  isRedirecting = true
  ElMessage.warning('登录已过期，请重新登录')
  import('@/router').then(({ default: router }) => {
    const current = router.currentRoute.value
    if (current.path === '/login') {
      isRedirecting = false
      return
    }
    router.replace({ path: '/login', query: { redirect: current.fullPath } }).catch(() => {})
    // 留出跳转窗口期，抑制并发 401 的重复提示
    setTimeout(() => { isRedirecting = false }, 500)
  }).catch(() => {
    window.location.replace('/login')
  })
}

// 用 refresh token 换新 access token（裸实例，不经过业务拦截器）
async function requestNewToken(refreshToken: string): Promise<{ access_token: string; expires_in?: number }> {
  const res = await refreshClient.post('/auth/refresh', { refresh_token: refreshToken })
  const body = res.data
  if (!body || body.code !== 0 || !body.data?.access_token) {
    throw new Error(body?.message || '刷新 token 失败')
  }
  return body.data
}

// 处理 40100-40199：刷新 token 后重试原请求；刷新失败则清登录态并跳登录页
async function handleUnauthorized(config: InternalAxiosRequestConfig, message?: string): Promise<any> {
  const authStore = useAuthStore()
  const err = new Error(message || '登录已过期')

  // 明确跳过刷新的请求 / 已经重试过 / 没有 refresh token → 直接登出
  if (config.__skipAuthRefresh || config.__retried || !authStore.refreshToken) {
    if (!config.__skipAuthRefresh) {
      authStore.clearToken()
    }
    redirectToLogin()
    return Promise.reject(err)
  }

  // 正在刷新：排队等待刷新结果（成功拿新 token 重试，失败则 reject）
  if (isRefreshing) {
    const token = await new Promise<string>((resolve, reject) => {
      waiters.push({ resolve, reject })
    })
    config.__retried = true
    config.headers.Authorization = 'Bearer ' + token
    return service(config)
  }

  isRefreshing = true
  let newToken: string
  let expiresIn: number | undefined
  try {
    const res = await requestNewToken(authStore.refreshToken)
    newToken = res.access_token
    expiresIn = res.expires_in
  } catch (e) {
    // 刷新失败：清登录态、通知排队请求、跳转登录页
    authStore.clearToken()
    flushWaiters(null)
    redirectToLogin()
    return Promise.reject(err)
  } finally {
    isRefreshing = false
  }

  // 刷新成功：更新 token 与过期时间，唤醒排队请求
  authStore.setToken(newToken, undefined, expiresIn)
  flushWaiters(newToken)

  // 重试原请求（标记 __retried，重试后再 401 直接登出，不再循环）
  config.__retried = true
  config.headers.Authorization = 'Bearer ' + newToken
  return service(config)
}

// 请求拦截器
service.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    const authStore = useAuthStore()
    if (authStore.token) {
      config.headers.Authorization = 'Bearer ' + authStore.token
    }
    return config
  },
  (error) => {
    return Promise.reject(error)
  }
)

// 响应拦截器
service.interceptors.response.use(
  (response: AxiosResponse) => {
    const { code, message, data } = response.data

    // code === 0 成功
    if (code === 0) {
      return data
    }

    // 40100-40199 认证失败：刷新 token 或跳转登录页
    if (code >= 40100 && code <= 40199) {
      return handleUnauthorized(response.config, message)
    }

    // 其他错误
    ElMessage.error(message || '请求失败')
    return Promise.reject(new Error(message || '请求失败'))
  },
  (error) => {
    // 登出等跳过刷新的请求不弹网络错误提示
    if (!error?.config?.__skipAuthRefresh) {
      ElMessage.error(error.message || '网络错误')
    }
    return Promise.reject(error)
  }
)

export default service
