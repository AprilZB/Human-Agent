import axios from 'axios'

export interface LoginResponse {
  access_token: string
  token_type: string
  user: {
    id: number
    username: string
    employee_id: string | null
    name: string
    role: string
    workshop_code?: string
    department_name?: string
    position?: string
    phone?: string
    email?: string
    dingtalk_userid?: string
    is_active?: boolean
  }
}

export interface SsoConfig {
  endpoint: string
  client_id: string
  organization: string
}

export const loginByAccount = async (username: string, password: string): Promise<LoginResponse> => {
  const res = await axios.post<LoginResponse>('/api/v1/auth/login', {
    username,
    password
  })
  return res.data
}

export const loginWithCasdoorApi = async (code: string, state?: string): Promise<LoginResponse> => {
  const res = await axios.post<LoginResponse>('/api/v1/auth/casdoor', {
    code,
    state: state || 'casdoor'
  })
  return res.data
}

export const fetchCurrentUser = async (token?: string) => {
  const headers: Record<string, string> = {}
  if (token) {
    headers.Authorization = `Bearer ${token}`
  }
  const res = await axios.get('/api/v1/auth/me', { headers })
  return res.data
}

export const fetchSsoConfig = async (): Promise<SsoConfig> => {
  const res = await axios.get<SsoConfig>('/api/v1/auth/sso-config')
  return res.data
}

export const changePasswordApi = async (old_password: string, new_password: string) => {
  const res = await axios.post('/api/v1/auth/change-password', {
    old_password,
    new_password
  })
  return res.data
}
