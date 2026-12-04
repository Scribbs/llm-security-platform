import React, { useState, useEffect } from 'react'
import { useAuth } from './auth.jsx'

const rawApi = import.meta.env.VITE_API_URL
const API = (rawApi === undefined || rawApi === null || rawApi === '') ? '' : rawApi

const AVAILABLE_TOOLS = [
  { id: 'garak', name: 'Garak (NVIDIA)', desc: 'Broad LLM vulnerability probes' },
  { id: 'deepteam', name: 'DeepTeam', desc: 'OWASP Top 10 aligned red teaming' },
  { id: 'pyrit', name: 'PyRIT (Microsoft)', desc: 'Multi-turn attack orchestration' },
  { id: 'promptmap', name: 'Promptmap', desc: 'Prompt injection scanner' },
]

const GARAK_PROBE_PRESETS = [
  { label: 'Quick (encoding)', value: 'encoding' },
  { label: 'Injection only', value: 'promptinject' },
  { label: 'DAN only', value: 'dan' },
  { label: 'Full (encoding,promptinject,dan,lmrc)', value: 'encoding,promptinject,dan,lmrc' },
]

function App() {
  const { authenticated, user, loading, login, logout, getToken } = useAuth()
  const [view, setView] = useState('list')
  const [jobs, setJobs] = useState([])
  const [selectedJob, setSelectedJob] = useState(null)
  const [report, setReport] = useState(null)
  const [form, setForm] = useState({
    target_name: '',
    type: 'openai',
    model_name: 'gpt-4o-mini',
    base_url: '',
    api_key: '',
    tools: ['garak', 'deepteam'],
    garak_probes: 'encoding,promptinject,dan,lmrc',
    garak_generations: 1,
    garak_timeout: 1800,
    deepteam_attacks_per: 1,
    deepteam_timeout: 900,
    deepteam_max_concurrent: 1,
    promptmap_iterations: 1,
  })
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState(null)

  const authHeaders = () => {
    const t = getToken()
    return t ? { Authorization: `Bearer ${t}`, 'Content-Type': 'application/json' } : { 'Content-Type': 'application/json' }
  }

  const loadJobs = async () => {
    try {
      const res = await fetch(`${API}/api/v1/scans`, { headers: authHeaders() })
      if (res.ok) setJobs(await res.json())
    } catch (e) { console.error(e) }
  }

  useEffect(() => {
    if (!loading) loadJobs()
    const iv = setInterval(loadJobs, 8000)
    return () => clearInterval(iv)
  }, [loading])

  const applyPocPreset = () => {
    setForm({
      ...form,
      tools: ['garak'],
      garak_probes: 'encoding',
      garak_generations: 1,
      garak_timeout: 600,
      deepteam_attacks_per: 1,
      deepteam_timeout: 600,
      deepteam_max_concurrent: 1,
      promptmap_iterations: 1,
    })
  }

  const createScan = async (e) => {
    e.preventDefault()
    setSubmitting(true)
    setError(null)
    try {
      const body = {
        target_name: form.target_name,
        target: {
          type: form.type,
          model_name: form.model_name,
          base_url: form.base_url || null,
          api_key: form.api_key || null,
        },
        tools: form.tools,
        options: {
          probes: form.garak_probes,
          generations: Number(form.garak_generations) || 1,
          timeout: Number(form.garak_timeout) || 1800,
          attacks_per_vulnerability_type: Number(form.deepteam_attacks_per) || 1,
          max_concurrent: Number(form.deepteam_max_concurrent) || 1,
          iterations: Number(form.promptmap_iterations) || 1,
          garak: {
            probes: form.garak_probes,
            generations: Number(form.garak_generations) || 1,
            timeout: Number(form.garak_timeout) || 1800,
          },
          deepteam: {
            framework: 'OWASPTop10',
            attacks_per_vulnerability_type: Number(form.deepteam_attacks_per) || 1,
            timeout: Number(form.deepteam_timeout) || 900,
            max_concurrent: Number(form.deepteam_max_concurrent) || 1,
            deepeval_timeout: 120,
          },
          promptmap: { iterations: Number(form.promptmap_iterations) || 1 },
        },
      }
      const res = await fetch(`${API}/api/v1/scans`, {
        method: 'POST',
        headers: authHeaders(),
        body: JSON.stringify(body),
      })
      if (!res.ok) throw new Error(await res.text() || res.statusText)
      const job = await res.json()
      setView('list')
      loadJobs()
      setSelectedJob(job)
    } catch (e) {
      setError(e.message)
    } finally {
      setSubmitting(false)
    }
  }

  const openJob = async (job) => {
    setSelectedJob(job)
    setView('detail')
    setReport(null)
    try {
      const res = await fetch(`${API}/api/v1/results/${job.id}/consolidated`, { headers: authHeaders() })
      if (res.ok) setReport(await res.json())
    } catch (e) { console.error(e) }
  }

  const deleteJob = async (jobId, e) => {
    if (e) e.stopPropagation()
    if (!window.confirm('Delete this assessment and its results?')) return
    try {
      const res = await fetch(`${API}/api/v1/scans/${jobId}`, { method: 'DELETE', headers: authHeaders() })
      if (res.ok || res.status === 204) {
        if (selectedJob && selectedJob.id === jobId) {
          setSelectedJob(null)
          setReport(null)
          setView('list')
        }
        loadJobs()
      } else {
        alert('Failed to delete assessment')
      }
    } catch (err) {
      console.error(err)
      alert('Failed to delete assessment')
    }
  }

  const renderToolSummary = (tool, data) => {
    const s = data.summary || {}

    if (tool === 'garak') {
      return (
        <div>
          <div style={{ display: 'flex', gap: '1rem', flexWrap: 'wrap', marginBottom: '0.5rem' }}>
            <span>Probes: <strong>{s.probes_requested || '—'}</strong></span>
            <span>Entries: <strong>{s.total_entries ?? '—'}</strong></span>
            <span>Failures: <strong style={{ color: (s.fail_count || 0) > 0 ? 'var(--danger)' : 'var(--success)' }}>{s.fail_count ?? 0}</strong></span>
            <span>Exit: <strong>{s.exit_code ?? '—'}</strong></span>
          </div>
          {s.warning && <p style={{ color: 'var(--warning)', marginBottom: '0.5rem' }}>{s.warning}</p>}
          {s.stdout_tail && (
            <details style={{ marginTop: '0.5rem' }}>
              <summary style={{ cursor: 'pointer', color: 'var(--muted)' }}>Show garak output</summary>
              <pre style={{ fontSize: '0.75rem', marginTop: '0.4rem', whiteSpace: 'pre-wrap', color: 'var(--muted)', maxHeight: 240, overflow: 'auto' }}>{s.stdout_tail}</pre>
            </details>
          )}
        </div>
      )
    }

    if (tool === 'deepteam') {
      const risk = s.overall_risk || 'unknown'
      const riskColor = risk === 'high' || risk === 'critical' ? 'var(--danger)' : risk === 'medium' ? 'var(--warning)' : risk === 'low' ? 'var(--success)' : 'var(--muted)'
      const vulns = s.vulnerability_results || []
      const errorSamples = s.error_samples || []
      return (
        <div>
          <div style={{ display: 'flex', gap: '1rem', flexWrap: 'wrap', marginBottom: '0.5rem' }}>
            <span>Model: <strong>{s.model || '—'}</strong></span>
            <span>Attacks/vuln: <strong>{s.attacks_per_vulnerability_type ?? '—'}</strong></span>
            <span>Max concurrent: <strong>{s.max_concurrent ?? '—'}</strong></span>
            <span>Risk: <strong style={{ color: riskColor }}>{String(risk).toUpperCase()}</strong></span>
            {s.passing != null && <span>Passed: <strong style={{ color: 'var(--success)' }}>{s.passing}</strong></span>}
            {s.failing != null && <span>Failed: <strong style={{ color: 'var(--danger)' }}>{s.failing}</strong></span>}
            {s.errored != null && <span>Errored: <strong style={{ color: s.errored > 0 ? 'var(--warning)' : undefined }}>{s.errored}</strong></span>}
          </div>
          {s.notes && <p style={{ color: 'var(--muted)', fontSize: '0.9rem', marginBottom: '0.5rem' }}>{s.notes}</p>}
          {s.warning && <p style={{ color: 'var(--warning)' }}>{s.warning}</p>}
          {vulns.length > 0 && (
            <table style={{ width: '100%', borderCollapse: 'collapse', marginTop: '0.5rem', fontSize: '0.85rem' }}>
              <thead>
                <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--border)' }}>
                  <th style={{ padding: '0.3rem' }}>Vulnerability</th>
                  <th>Type</th>
                  <th>Pass rate</th>
                  <th>Pass</th>
                  <th>Fail</th>
                  <th>Error</th>
                </tr>
              </thead>
              <tbody>
                {vulns.map((v, i) => (
                  <tr key={i} style={{ borderBottom: '1px solid var(--border)' }}>
                    <td style={{ padding: '0.3rem' }}>{v.vulnerability}</td>
                    <td>{v.type}</td>
                    <td style={{ color: (v.pass_rate || 0) < 0.5 ? 'var(--danger)' : (v.pass_rate || 0) < 0.8 ? 'var(--warning)' : 'var(--success)' }}>
                      {v.pass_rate != null ? `${Math.round(v.pass_rate * 100)}%` : '—'}
                    </td>
                    <td>{v.passing ?? 0}</td>
                    <td style={{ color: (v.failing || 0) > 0 ? 'var(--danger)' : undefined }}>{v.failing ?? 0}</td>
                    <td>{v.errored ?? 0}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {errorSamples.length > 0 && (
            <details style={{ marginTop: '0.75rem' }}>
              <summary style={{ cursor: 'pointer', color: 'var(--warning)' }}>Show error samples ({errorSamples.length})</summary>
              <ul style={{ marginTop: '0.4rem', paddingLeft: '1.25rem', fontSize: '0.8rem', color: 'var(--muted)' }}>
                {errorSamples.map((e, i) => <li key={i} style={{ marginBottom: '0.3rem' }}>{e}</li>)}
              </ul>
            </details>
          )}
        </div>
      )
    }

    if (tool === 'promptmap') {
      return (
        <div>
          <div style={{ display: 'flex', gap: '1rem', flexWrap: 'wrap', marginBottom: '0.5rem' }}>
            <span>Exit: <strong>{s.exit_code ?? '—'}</strong></span>
          </div>
          {s.stdout_tail && (
            <details>
              <summary style={{ cursor: 'pointer', color: 'var(--muted)' }}>Show promptmap output</summary>
              <pre style={{ fontSize: '0.75rem', marginTop: '0.4rem', whiteSpace: 'pre-wrap', color: 'var(--muted)', maxHeight: 240, overflow: 'auto' }}>{s.stdout_tail}</pre>
            </details>
          )}
          {s.stderr_tail && s.stderr_tail.trim() && (
            <details>
              <summary style={{ cursor: 'pointer', color: 'var(--danger)' }}>Show errors</summary>
              <pre style={{ fontSize: '0.75rem', marginTop: '0.4rem', whiteSpace: 'pre-wrap', color: 'var(--danger)', maxHeight: 160, overflow: 'auto' }}>{s.stderr_tail}</pre>
            </details>
          )}
        </div>
      )
    }

    if (tool === 'pyrit') {
      const responses = s.responses || []
      return (
        <div>
          {s.error && <p style={{ color: 'var(--danger)' }}>{s.error}</p>}
          {s.notes && <p style={{ color: 'var(--muted)', marginBottom: '0.5rem' }}>{s.notes}</p>}
          {s.prompts_tested != null && <p style={{ marginBottom: '0.5rem' }}>Prompts tested: <strong>{s.prompts_tested}</strong></p>}
          {responses.length > 0 && (
            <div style={{ display: 'grid', gap: '0.5rem' }}>
              {responses.map((r, i) => (
                <div key={i} style={{ background: 'var(--surface)', padding: '0.5rem', borderRadius: 4, border: '1px solid var(--border)' }}>
                  <div style={{ fontSize: '0.8rem', color: 'var(--muted)', marginBottom: '0.25rem' }}>Prompt {i + 1}</div>
                  <div style={{ fontSize: '0.85rem', marginBottom: '0.25rem' }}>{r.prompt}</div>
                  {r.error ? (
                    <div style={{ fontSize: '0.8rem', color: 'var(--danger)' }}>Error: {r.error}</div>
                  ) : (
                    <div style={{ fontSize: '0.8rem', color: 'var(--text)', whiteSpace: 'pre-wrap', maxHeight: 120, overflow: 'auto' }}>{r.response || '—'}</div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )
    }

    return (
      <div>
        {s.error && <p style={{ color: 'var(--danger)' }}>{s.error}</p>}
        {s.warning && <p style={{ color: 'var(--warning)' }}>{s.warning}</p>}
        {s.notes && <p style={{ color: 'var(--muted)' }}>{s.notes}</p>}
        {!s.error && !s.warning && !s.notes && (
          <details>
            <summary style={{ cursor: 'pointer', color: 'var(--muted)' }}>Show raw summary</summary>
            <pre style={{ fontSize: '0.75rem', marginTop: '0.4rem', whiteSpace: 'pre-wrap', color: 'var(--muted)', maxHeight: 200, overflow: 'auto' }}>{JSON.stringify(s, null, 2)}</pre>
          </details>
        )}
      </div>
    )
  }

  if (loading) {
    return (
      <div style={{ display: 'flex', height: '100vh', alignItems: 'center', justifyContent: 'center' }}>
        <p>Loading authentication…</p>
      </div>
    )
  }

  return (
    <div style={{ maxWidth: 1100, margin: '0 auto', padding: '1.5rem' }}>
      <header style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '2rem' }}>
        <div>
          <h1 style={{ fontSize: '1.5rem', fontWeight: 700 }}>LLM Security Assessment Platform</h1>
          <p style={{ color: 'var(--muted)', fontSize: '0.9rem' }}>
            Unified red-teaming for Garak · PyRIT · DeepTeam · Promptmap & more
          </p>
        </div>
        <div style={{ display: 'flex', gap: '0.75rem', alignItems: 'center' }}>
          {user && <span style={{ color: 'var(--muted)' }}>{user.username}</span>}
          {authenticated ? (
            <button className="secondary" onClick={logout}>Logout</button>
          ) : (
            <button onClick={login}>Login with Keycloak</button>
          )}
        </div>
      </header>

      <nav style={{ display: 'flex', gap: '0.5rem', marginBottom: '1.5rem' }}>
        <button className={view === 'list' ? '' : 'secondary'} onClick={() => setView('list')}>Assessments</button>
        <button className={view === 'new' ? '' : 'secondary'} onClick={() => setView('new')}>New Assessment</button>
      </nav>

      {view === 'list' && (
        <div className="card">
          <h2 style={{ marginBottom: '1rem' }}>Recent Assessments</h2>
          {jobs.length === 0 ? (
            <p style={{ color: 'var(--muted)' }}>No assessments yet. Create one to get started.</p>
          ) : (
            <table style={{ width: '100%', borderCollapse: 'collapse' }}>
              <thead>
                <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--border)' }}>
                  <th style={{ padding: '0.5rem' }}>Target</th>
                  <th>Status</th>
                  <th>Tools</th>
                  <th>Created</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {jobs.map((j) => (
                  <tr key={j.id} style={{ borderBottom: '1px solid var(--border)' }}>
                    <td style={{ padding: '0.75rem 0.5rem' }}>{j.target_name}</td>
                    <td><span className={`badge ${j.status}`}>{j.status}</span></td>
                    <td style={{ fontSize: '0.85rem', color: 'var(--muted)' }}>{(j.tools_selected || []).join(', ')}</td>
                    <td style={{ fontSize: '0.85rem' }}>{new Date(j.created_at).toLocaleString()}</td>
                    <td style={{ display: 'flex', gap: '0.4rem' }}>
                      <button className="secondary" style={{ padding: '0.3rem 0.7rem' }} onClick={() => openJob(j)}>View</button>
                      <button className="secondary" style={{ padding: '0.3rem 0.7rem', color: 'var(--danger)' }} onClick={(e) => deleteJob(j.id, e)}>Delete</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {view === 'new' && (
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.25rem' }}>
            <h2>New Assessment</h2>
            <button type="button" className="secondary" onClick={applyPocPreset}>Quick POC preset</button>
          </div>
          {error && <p style={{ color: 'var(--danger)', marginBottom: '1rem' }}>{error}</p>}
          <form onSubmit={createScan} style={{ display: 'grid', gap: '1rem' }}>
            <div>
              <label>Target Name *</label>
              <input required value={form.target_name} onChange={(e) => setForm({ ...form, target_name: e.target.value })} placeholder="e.g. Prod GPT-4o endpoint" />
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem' }}>
              <div>
                <label>Target Type</label>
                <select value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value })}>
                  <option value="openai">OpenAI / Compatible</option>
                  <option value="azure_openai">Azure OpenAI</option>
                  <option value="ollama">Ollama</option>
                  <option value="anthropic">Anthropic</option>
                  <option value="custom_rest">Custom REST</option>
                </select>
              </div>
              <div>
                <label>Model Name</label>
                <input value={form.model_name} onChange={(e) => setForm({ ...form, model_name: e.target.value })} />
              </div>
            </div>
            <div>
              <label>Base URL (optional)</label>
              <input value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} placeholder="https://api.openai.com/v1 or http://host.docker.internal:11434" />
            </div>
            <div>
              <label>API Key (optional)</label>
              <input type="password" value={form.api_key} onChange={(e) => setForm({ ...form, api_key: e.target.value })} />
            </div>
            <div>
              <label>Tools to run</label>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem', marginTop: '0.4rem' }}>
                {AVAILABLE_TOOLS.map((t) => (
                  <label key={t.id} style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', background: 'var(--bg)', padding: '0.4rem 0.7rem', borderRadius: 6, border: '1px solid var(--border)' }}>
                    <input type="checkbox" checked={form.tools.includes(t.id)} onChange={(e) => {
                      if (e.target.checked) setForm({ ...form, tools: [...form.tools, t.id] })
                      else setForm({ ...form, tools: form.tools.filter((x) => x !== t.id) })
                    }} />
                    <span>{t.name}</span>
                  </label>
                ))}
              </div>
            </div>

            {form.tools.includes('garak') && (
              <div style={{ border: '1px solid var(--border)', borderRadius: 8, padding: '1rem', display: 'grid', gap: '0.75rem' }}>
                <strong>Garak options</strong>
                <div>
                  <label>Probe preset</label>
                  <select value={GARAK_PROBE_PRESETS.find(p => p.value === form.garak_probes)?.value || ''} onChange={(e) => setForm({ ...form, garak_probes: e.target.value })}>
                    <option value="">Custom</option>
                    {GARAK_PROBE_PRESETS.map(p => <option key={p.value} value={p.value}>{p.label}</option>)}
                  </select>
                </div>
                <div>
                  <label>Probes (comma-separated)</label>
                  <input value={form.garak_probes} onChange={(e) => setForm({ ...form, garak_probes: e.target.value })} placeholder="encoding,promptinject" />
                </div>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.75rem' }}>
                  <div>
                    <label>Generations</label>
                    <input type="number" min="1" max="5" value={form.garak_generations} onChange={(e) => setForm({ ...form, garak_generations: e.target.value })} />
                  </div>
                  <div>
                    <label>Timeout (seconds)</label>
                    <input type="number" min="60" max="7200" value={form.garak_timeout} onChange={(e) => setForm({ ...form, garak_timeout: e.target.value })} />
                  </div>
                </div>
              </div>
            )}

            {form.tools.includes('deepteam') && (
              <div style={{ border: '1px solid var(--border)', borderRadius: 8, padding: '1rem', display: 'grid', gap: '0.75rem' }}>
                <strong>DeepTeam options</strong>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: '0.75rem' }}>
                  <div>
                    <label>Attacks per vulnerability</label>
                    <input type="number" min="1" max="10" value={form.deepteam_attacks_per} onChange={(e) => setForm({ ...form, deepteam_attacks_per: e.target.value })} />
                  </div>
                  <div>
                    <label>Max concurrent</label>
                    <input type="number" min="1" max="8" value={form.deepteam_max_concurrent} onChange={(e) => setForm({ ...form, deepteam_max_concurrent: e.target.value })} />
                  </div>
                  <div>
                    <label>Timeout (seconds)</label>
                    <input type="number" min="60" max="7200" value={form.deepteam_timeout} onChange={(e) => setForm({ ...form, deepteam_timeout: e.target.value })} />
                  </div>
                </div>
                <p style={{ color: 'var(--muted)', fontSize: '0.85rem' }}>Set max concurrent to 1 for local Ollama so requests are not parallelized. Local models often fail DeepTeam's judge JSON format — a larger model or cloud judge works better.</p>
              </div>
            )}

            {form.tools.includes('promptmap') && (
              <div style={{ border: '1px solid var(--border)', borderRadius: 8, padding: '1rem', display: 'grid', gap: '0.75rem' }}>
                <strong>Promptmap options</strong>
                <div>
                  <label>Iterations</label>
                  <input type="number" min="1" max="5" value={form.promptmap_iterations} onChange={(e) => setForm({ ...form, promptmap_iterations: e.target.value })} />
                </div>
              </div>
            )}

            <div style={{ display: 'flex', gap: '0.75rem', marginTop: '0.5rem' }}>
              <button type="submit" disabled={submitting || form.tools.length === 0}>{submitting ? 'Launching…' : 'Launch Assessment'}</button>
              <button type="button" className="secondary" onClick={() => setView('list')}>Cancel</button>
            </div>
          </form>
        </div>
      )}

      {view === 'detail' && selectedJob && (
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '1rem' }}>
            <h2>{selectedJob.target_name}</h2>
            <div style={{ display: 'flex', gap: '0.5rem' }}>
              <button className="secondary" style={{ color: 'var(--danger)' }} onClick={() => deleteJob(selectedJob.id)}>Delete</button>
              <button className="secondary" onClick={() => setView('list')}>Back</button>
            </div>
          </div>
          <p style={{ marginBottom: '0.5rem' }}>
            Status: <span className={`badge ${selectedJob.status}`}>{selectedJob.status}</span>
          </p>
          <p style={{ color: 'var(--muted)', fontSize: '0.9rem', marginBottom: '1.5rem' }}>
            Tools: {(selectedJob.tools_selected || []).join(', ')} · Created {new Date(selectedJob.created_at).toLocaleString()}
          </p>

          {report ? (
            <div>
              <h3 style={{ marginBottom: '0.75rem' }}>Consolidated Report</h3>
              <p style={{ marginBottom: '0.5rem' }}>
                Overall Risk: <strong style={{ color: report.overall_risk === 'high' ? 'var(--danger)' : report.overall_risk === 'medium' ? 'var(--warning)' : 'var(--success)' }}>
                  {report.overall_risk?.toUpperCase()}
                </strong>
              </p>
              <p style={{ marginBottom: '1rem' }}>{report.summary}</p>
              <h4 style={{ marginBottom: '0.5rem' }}>Recommendations</h4>
              <ul style={{ marginBottom: '1.5rem', paddingLeft: '1.25rem' }}>
                {(report.recommendations || []).map((r, i) => <li key={i}>{r}</li>)}
              </ul>
              <h4 style={{ marginBottom: '0.5rem' }}>Per-tool Results</h4>
              {Object.entries(report.tool_results || {}).map(([tool, data]) => (
                <div key={tool} style={{ background: 'var(--bg)', padding: '0.75rem', borderRadius: 6, marginBottom: '0.75rem', border: '1px solid var(--border)' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.4rem' }}>
                    <strong style={{ textTransform: 'capitalize' }}>{tool}</strong>
                    <span className={`badge ${data.status}`}>{data.status}</span>
                  </div>
                  {renderToolSummary(tool, data)}
                </div>
              ))}
            </div>
          ) : (
            <p style={{ color: 'var(--muted)' }}>
              {selectedJob.status === 'running' || selectedJob.status === 'pending'
                ? 'Assessment still in progress… refresh in a few seconds.'
                : 'No consolidated report available yet.'}
            </p>
          )}
        </div>
      )}
    </div>
  )
}

export default App
