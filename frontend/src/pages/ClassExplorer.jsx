import { useMemo, useState } from 'react'
import { Check, GitMerge, Plus, X } from 'lucide-react'
import { api } from '../services/api'
import { useApi } from '../hooks/useApi'
import { useToast } from '../hooks/useToast'
import { Badge, Banner, Btn, Card, ErrorNote, Field, KV, Loading, PageHead, StatusBadge, Table } from '../components/ui'
import { dateTime, label, num } from '../components/format'

function Tree({ nodes, kids, sel, onSel, depth = 0 }) {
  return nodes.map((c) => (
    <div key={c.id}>
      <div className={`tree-row ${sel === c.id ? 'sel' : ''}`} onClick={() => onSel(c.id)} role="button" tabIndex={0} onKeyDown={(e) => e.key === 'Enter' && onSel(c.id)} style={{ opacity: ['rejected', 'merged', 'deprecated'].includes(c.status) ? 0.6 : 1 }}>
        <code>{c.code}</code><b className="grow">{c.name}</b><StatusBadge status={c.status} />{c.feedback_count > 0 && <span className="small muted">{c.feedback_count} fb</span>}
      </div>
      {(kids[c.id] || []).length > 0 && <div className="tree-children"><Tree nodes={kids[c.id]} kids={kids} sel={sel} onSel={onSel} depth={depth + 1} /></div>}
    </div>
  ))
}

export default function ClassExplorer() {
  const toast = useToast()
  const { data, error, reload } = useApi(api.classes.list, [], { poll: 8000 })
  const { data: sources } = useApi(api.feedback.sources, [])
  const [sel, setSel] = useState(null), [approver, setApprover] = useState('maintenance_engineer'), [err, setErr] = useState(null), [busy, setBusy] = useState(null)
  const [form, setForm] = useState({ name: '', description: '', parent_code: '' })
  const { data: det, reload: reloadDet } = useApi(() => api.classes.get(sel), [sel], { enabled: sel != null })

  const byId = useMemo(() => Object.fromEntries((data?.classes || []).map((c) => [c.id, c])), [data])
  const kids = useMemo(() => {
    const k = {}
    for (const c of data?.classes || []) if (c.parent_id) (k[c.parent_id] ||= []).push(c)
    return k
  }, [data])
  if (!data) return <div className="page"><PageHead title="Semantic class explorer" />{error ? <ErrorNote error={error} /> : <Loading />}</div>
  const roots = data.classes.filter((c) => !c.parent_id)
  const pending = data.proposals.filter((p) => p.status === 'pending')
  const act = async (name, fn, msg) => { setBusy(name); setErr(null); try { await fn(); toast(msg); await reload(); if (sel != null) reloadDet() } catch (e) { setErr(e.message) } finally { setBusy(null) } }

  return (
    <div className="page">
      <PageHead title="Semantic class explorer">Semantic classes are concepts extracted from feedback — separate from the edge model’s Normal/Anomaly labels. A single sentence can only create a <i>pending</i> proposal; it becomes active after validation or authorised approval.</PageHead>
      <ErrorNote error={err} />
      <div className="grid g-side">
        <Card title="Class hierarchy" sub={`${data.classes.length} classes · ${data.embedding.name} · duplicate ≥ ${data.thresholds.duplicate}, match ≥ ${data.thresholds.match}`}>
          <div className="stack" style={{ gap: 2 }}><Tree nodes={roots} kids={kids} sel={sel} onSel={setSel} /></div>
        </Card>
        <Card title={det ? `${det.class.code} · ${det.class.name}` : 'Class detail'} sub={det ? `version ${det.class.version} · origin ${det.class.origin}` : 'Select a class in the hierarchy.'} actions={det && <StatusBadge status={det.class.status} />}>
          {!det ? <div className="empty">Select a class to see its history, relationships and similar classes.</div> : (
            <div className="stack">
              <p>{det.class.description || <span className="muted">No description.</span>}</p>
              <div className="grid g2">
                <div><h3>Class history</h3><div className="timeline" style={{ marginTop: 8 }}>{det.history.map((h) => <div key={h.id}><i className="pt" /><div><b>{label(h.event)}</b> <span className="muted small">v{h.version} · {h.actor}</span><small>{dateTime(h.ts)} · {h.reason}</small></div></div>)}</div></div>
                <div className="stack">
                  <div><h3>Relationships</h3>{det.relationships.length ? det.relationships.map((r) => <div key={r.id} className="small" style={{ marginTop: 5 }}><Badge>{label(r.relation_type)}</Badge> {byId[r.from_class_id]?.code} → {byId[r.to_class_id]?.code}{r.score != null && ` (${num(r.score)})`}</div>) : <span className="muted small">None</span>}</div>
                  <div><h3>Similar classes</h3>{det.similar.length ? det.similar.map((s) => <div key={s.class_id} className="small" style={{ marginTop: 5 }}><code>{s.code}</code> {s.name} <Badge tone={s.score >= data.thresholds.duplicate ? 'amber' : 'neutral'}>{s.score}</Badge></div>) : <span className="muted small">None</span>}</div>
                  <div><h3>Source feedback</h3>{det.feedback.length ? det.feedback.slice(0, 4).map((f) => <div key={f.id} className="small" style={{ marginTop: 5 }}><b>{f.public_id}</b> <StatusBadge status={f.status} /></div>) : <span className="muted small">Seeded class</span>}</div>
                </div>
              </div>
            </div>
          )}
        </Card>
      </div>
      <div className="grid g2">
        <Card title="Pending class proposals" sub="Approval requires an authorised source" actions={
          <select value={approver} onChange={(e) => setApprover(e.target.value)} style={{ width: 'auto' }} aria-label="Approver">{(sources?.items || []).map((s) => <option key={s.id} value={s.id}>{s.display_name}{s.can_approve ? '' : ' (not authorised)'}</option>)}</select>} flush>
          <Table empty="No pending proposals." rows={pending.map((p) => ({ ...p, id: p.id }))} columns={[
            { key: 'n', title: 'Proposal', render: (p) => <div><b>{byId[p.class_id]?.code} · {p.name}</b><div className="muted small">{p.description}</div></div> },
            { key: 'near', title: 'Nearest', render: (p) => (p.nearest_class_id ? `${byId[p.nearest_class_id]?.code} (${num(p.nearest_score)})` : '–') },
            { key: 'a', title: '', render: (p) => <span className="row">
              <Btn size="sm" icon={Check} busy={busy === `a${p.id}`} onClick={() => act(`a${p.id}`, () => api.classes.approve(p.class_id, { approver_id: approver, reason: 'approved in class explorer' }), `${byId[p.class_id]?.code} approved`)}>Approve</Btn>
              <Btn size="sm" kind="danger" icon={X} busy={busy === `r${p.id}`} onClick={() => act(`r${p.id}`, () => api.classes.reject(p.class_id, { approver_id: approver, reason: 'rejected in class explorer' }), `${byId[p.class_id]?.code} rejected`)}>Reject</Btn></span> }]} />
        </Card>
        <Card title="Duplicate classes" sub="Pairs above the semantic duplicate threshold" flush>
          <Table empty="No duplicate classes detected." rows={data.duplicates.map((d, i) => ({ ...d, id: i }))} columns={[
            { key: 'p', title: 'Pair', render: (d) => `${d.a.code} ${d.a.name} ↔ ${d.b.code} ${d.b.name}` }, { key: 's', title: 'Similarity', right: true, render: (d) => d.score },
            { key: 'm', title: '', render: (d) => <Btn size="sm" icon={GitMerge} busy={busy === `m${d.a.id}${d.b.id}`} onClick={() => act(`m${d.a.id}${d.b.id}`, () => api.classes.merge(d.b.id, { approver_id: approver, into_id: d.a.id, reason: 'semantic duplicate' }), `${d.b.code} merged into ${d.a.code}`)}>Merge {d.b.code} → {d.a.code}</Btn> }]} />
        </Card>
      </div>
      <div className="grid g2">
        <Card title="Propose a class manually">
          <div className="stack">
            <Field label="Name"><input type="text" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            <Field label="Description"><input type="text" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
            <Field label="Parent class (optional)"><select value={form.parent_code} onChange={(e) => setForm({ ...form, parent_code: e.target.value })}><option value="">None</option>{data.classes.filter((c) => c.status === 'active').map((c) => <option key={c.id} value={c.code}>{c.code} · {c.name}</option>)}</select></Field>
            <Btn icon={Plus} busy={busy === 'prop'} disabled={form.name.trim().length < 2} onClick={() => act('prop', () => api.classes.propose({ ...form, parent_code: form.parent_code || null, proposer_id: 'operator_1' }), 'Proposal created (pending)')}>Propose</Btn>
          </div>
        </Card>
        <Card title="Class relationships" flush>
          <Table maxHeight={260} empty="No relationships." rows={data.relationships} columns={[
            { key: 'f', title: 'From', render: (r) => byId[r.from_class_id]?.code }, { key: 't', title: 'Relation', render: (r) => <Badge>{label(r.relation_type)}</Badge> },
            { key: 'to', title: 'To', render: (r) => byId[r.to_class_id]?.code }, { key: 's', title: 'Score', right: true, render: (r) => (r.score != null ? num(r.score) : '–') }]} />
        </Card>
      </div>
    </div>
  )
}
