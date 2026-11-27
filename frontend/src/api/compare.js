import { api } from './home'

export const getCompareOptions = () => api('/compare/options', {}, false)
export const getPeers = (p) => api('/compare/peers', p, false)
export const getCompare = (p) => api('/compare', p, false)