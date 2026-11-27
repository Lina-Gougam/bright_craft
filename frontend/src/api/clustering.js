import { api } from './home'

async function getClusterAnomalies() {
    const items = []
    let response
    do {
        response = await api('/anomalies', {
            include_watch: 'true',
            limit: '200',
            offset: String(items.length),
        }, false)
        items.push(...response.items)
    } while (items.length < response.total && response.items.length > 0)
    return items
}

export async function getBackendClusters() {
    const [clusters, anomalies] = await Promise.all([
        api('/clusters', {}, false),
        getClusterAnomalies(),
    ])
    return { ...clusters, anomalies }
}