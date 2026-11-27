import { Spark } from './Charts'

export default function Kpi({ label, big, sub, v }) {
    return <div className="card kpi"><small>{label}</small><b>{big}</b><span>{sub}</span><Spark v={v} /></div>
}