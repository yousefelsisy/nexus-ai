import { authFetch, getAccessToken } from './auth'
const API_BASE = import.meta.env.VITE_API_BASE ?? ''
export interface PairOption { host: string; port: number; payload: string; qr_svg: string }
export interface PairToken { token: string; expires_in: number; port: number; lan: boolean; addresses: string[]; options: PairOption[] }
export async function createPairingToken(): Promise<PairToken> {
  const r = await authFetch(`${API_BASE}/pairing/token`, { method: 'POST', headers: { Authorization: `Bearer ${getAccessToken()}` } })
  if (!r.ok) throw new Error('pairing failed')
  return r.json()
}
