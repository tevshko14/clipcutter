import { clsx } from 'clsx'
import { twMerge } from 'tailwind-merge'

export function cn(...inputs) {
  return twMerge(clsx(inputs))
}

export function fmtNum(n) {
  const v = Number(n || 0)
  return Number.isFinite(v) ? v.toLocaleString() : '0'
}

export function estDurationBadge(estRangeMin) {
  const num = parseFloat(String(estRangeMin || '16.5').split(/[–-]/)[0].replace(/[^\d.]/g, '')) || 16.5
  const mins = Math.max(1, Math.floor(num))
  const secs = Math.min(59, Math.round((num - Math.floor(num)) * 60))
  return `${mins}:${String(secs).padStart(2, '0')}`
}
