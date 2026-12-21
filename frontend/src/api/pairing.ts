const API_BASE = import.meta.env.VITE_API_BASE ?? 'http://127.0.0.1:8000'
export interface PairOption { host: string; port: number; payload: string; qr_svg: string }
export interface PairToken { token: string; expires_in: number; port: number; lan: boolean; addresses: string[]; options: PairOption[] }
export async function createPairingToken(): Promise<PairToken> {
  const r = await fetch(`${API_BASE}/pairing/token`, { method: 'POST', headers: { Authorization: `Bearer ${localStorage.getItem('access_token')}` } })
  if (!r.ok) throw new Error('pairing failed')
  return r.json()
}
