import { useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { getHealth, getHomeHealth } from '../api/home'

const DAYS = { day: 1, week: 7, month: 30, year: 365 }
const iso = (d) => d.toISOString().slice(0, 10)

export function useFilters({ backend = false } = {}) {
    const [sp, setSp] = useSearchParams()
    const health = useQuery({
        queryKey: ['health', backend],
        queryFn: backend ? getHomeHealth : getHealth,
    })
    const period = sp.get('period') || 'week'
    const asOf = health.data?.data_as_of
    const rangeFrom = sp.get('range_from') || ''
    const rangeTo = sp.get('range_to') || ''
    const customRange = Boolean(rangeFrom && rangeTo && rangeFrom <= rangeTo)
    const to = customRange ? rangeTo : asOf
    const from = customRange ? rangeFrom : !asOf ? undefined
        : period === 'month' ? asOf.slice(0, 8) + '01'
            : period === 'year' ? asOf.slice(0, 5) + '01-01'
                : iso(new Date(new Date(asOf).getTime() - (DAYS[period] - 1) * 864e5))
    const set = (k, v) => {
        const n = new URLSearchParams(sp)
        if (k === 'period') {
            n.delete('range_from')
            n.delete('range_to')
        }
        if (v) n.set(k, v)
        else n.delete(k)
        setSp(n, { replace: true })
    }
    const setRange = (start, end) => {
        const n = new URLSearchParams(sp)
        n.set('range_from', start)
        n.set('range_to', end)
        setSp(n, { replace: true })
    }
    const clearRange = () => {
        const n = new URLSearchParams(sp)
        n.delete('range_from')
        n.delete('range_to')
        setSp(n, { replace: true })
    }
    return {
        period, asOf, from, to, customRange, set, setRange, clearRange,
        merchant: sp.get('merchant') || '', category: sp.get('category') || '', channel: sp.get('channel') || '',
        params: { from, to, merchant: sp.get('merchant') || undefined, category: sp.get('category') || undefined, channel: sp.get('channel') || undefined },
        ready: backend ? health.isSuccess : !!asOf,
        health,
    }
}