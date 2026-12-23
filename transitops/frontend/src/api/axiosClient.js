// Owner: Dev D — set up once, everyone else imports this, don't create a second instance.
import axios from 'axios'
import { errorText } from './errorText.js'

const axiosClient = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000',
})

axiosClient.interceptors.request.use((config) => {
  const token = localStorage.getItem('token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

axiosClient.interceptors.response.use(null, (error) => {
  const answer = error.response?.data
  if (answer?.detail) answer.detail = errorText(answer.detail)
  return Promise.reject(error)
})

export default axiosClient
