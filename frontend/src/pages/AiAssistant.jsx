import { useState, useRef, useEffect, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Sparkles, Send, Globe, Loader, Key, Database, ArrowRight, Search, Upload,
  BarChart3, FileText, Download, ListChecks, CheckCircle2, GitCompare, X,
} from 'lucide-react';
import {
  ResponsiveContainer, BarChart, Bar, LineChart, Line, PieChart, Pie, Cell,
  ScatterChart, Scatter, XAxis, YAxis, CartesianGrid, Tooltip,
} from 'recharts';
import { useAuth } from '../context/AuthContext';

const COLORS = ['#7c4dff', '#00e5ff', '#00e676', '#ffea00', '#ff5252', '#ff9800', '#e040fb', '#18ffff'];
const MAX_COMPARE = 10;

const WEB_EXAMPLES = [
  'Population of India', 'Population of Nigeria', 'GDP of Brazil', 'GDP of Japan',
  'Life expectancy by country', 'CO2 emissions by country', 'Internet users percentage',
  'Unemployment rate worldwide', 'Literacy rate by country', 'Access to electricity by country',
  'Fertility rate trends', 'Health expenditure by country', 'Trade as % of GDP',
  'Access to safe drinking water', 'Birth rate by country', 'Death rate by country',
];
const DATASET_EXAMPLES = [
  'Summarize this dataset', 'Give me key insights', 'Show a bar chart', 'Show a trend over time',
  'Top rows by the main metric', 'Which category has the highest total?', 'Export to Excel', 'Export as PDF',
];
const pick = (arr, n) => [...arr].sort(() => Math.random() - 0.5).slice(0, n);
const TOOL_META = {
  search_public_datasets: [Search, 'Searched sources'], list_my_datasets: [ListChecks, 'Listed datasets'],
  get_dataset_summary: [FileText, 'Summarized'], query_dataset: [Database, 'Queried'],
  create_chart: [BarChart3, 'Built chart'], export_dataset: [Download, 'Exported'],
  compare_datasets: [GitCompare, 'Compared'],
};

export default function AiAssistant() {
  const { api_url, getHeaders } = useAuth();
  const navigate = useNavigate();
  const [messages, setMessages] = useState([{
    role: 'ai',
    reply: "Hi! I'm your data assistant. Pick a dataset on the left to analyze it, tick 2–10 to compare them, or leave none selected and ask me to find data from public sources.",
  }]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [datasets, setDatasets] = useState([]);
  const [selected, setSelected] = useState([]); // array of dataset ids
  const [dsFilter, setDsFilter] = useState('');
  const scrollRef = useRef(null);
  const uploadRef = useRef(null);

  useEffect(() => { fetchDatasets(); }, []);
  useEffect(() => { scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' }); }, [messages, loading]);

  const fetchRaw = async () => {
    const r = await fetch(`${api_url}/api/datasets`, { headers: getHeaders() });
    const d = r.ok ? await r.json() : [];
    return (Array.isArray(d) ? d : d.data || []).filter(x => x.status === 'SUCCESS');
  };
  const fetchDatasets = async () => { try { setDatasets(await fetchRaw()); } catch { /* ignore */ } };

  const mode = selected.length === 0 ? 'web' : selected.length === 1 ? 'single' : 'compare';
  const single = mode === 'single' ? datasets.find(d => d.id === selected[0]) : null;

  const toggle = (id) => setSelected(prev =>
    prev.includes(id) ? prev.filter(x => x !== id)
      : prev.length >= MAX_COMPARE ? prev : [...prev, id]);

  const suggestions = useMemo(
    () => (mode === 'web' ? pick(WEB_EXAMPLES, 4) : mode === 'single' ? pick(DATASET_EXAMPLES, 4) : []),
    [mode, single?.id]
  );

  const addAI = (m) => setMessages(prev => [...prev, { role: 'ai', ...m }]);

  // Poll a dataset until it finishes processing, then add it to the column + select it.
  const pollAndSelect = async (datasetId, label) => {
    for (let i = 0; i < 20; i++) {
      await new Promise(res => setTimeout(res, 2000));
      const s = await (await fetch(`${api_url}/api/uploads/${datasetId}/status`, { headers: getHeaders() })).json();
      if (s.status === 'SUCCESS') {
        const now = await fetchRaw(); setDatasets(now);
        setSelected(prev => (prev.includes(datasetId) || prev.length >= MAX_COMPARE ? prev : [...prev, datasetId]));
        addAI({ reply: `✅ Imported & structured **${label}** (${s.row_count} rows). Selected it on the left — analyze it, or tick another to compare.` });
        return;
      }
      if (s.status === 'FAILED') { addAI({ reply: `⚠️ Couldn't process "${label}". ${s.error_message || ''}` }); return; }
    }
    addAI({ reply: `Still processing "${label}" — it'll appear in the list shortly.` });
  };

  // Upload your OWN file straight into this column (CSV/XLSX/PDF/ZIP). It lands in
  // the dataset list, auto-selected, just like a chat-collected dataset.
  const uploadFile = async (file) => {
    if (!file || loading) return;
    const base = file.name.replace(/\.[^.]+$/, '');
    setLoading(true);
    addAI({ reply: `Uploading "${file.name}"…` });
    try {
      const fd = new FormData();
      fd.append('file', file); fd.append('name', base); fd.append('visibility', 'PRIVATE');
      const r = await fetch(`${api_url}/api/uploads`, { method: 'POST', headers: getHeaders(), body: fd });
      const d = await r.json();
      if (!r.ok) { addAI({ reply: `⚠️ Upload failed: ${d.detail || 'unknown error'}` }); return; }
      if (d.status === 'ZIP_UPLOADED') {
        addAI({ reply: `"${file.name}" contains ${d.files.length} file(s). Pick one to import:`, zip: { datasetId: d.dataset_id, files: d.files } });
        return;
      }
      if (!d.dataset_id) { addAI({ reply: '⚠️ Upload failed: no dataset id returned.' }); return; }
      await pollAndSelect(d.dataset_id, base);
    } catch { addAI({ reply: '⚠️ Network error during upload.' }); }
    finally { setLoading(false); }
  };

  // After a ZIP upload, process the chosen inner file.
  const selectZipFile = async (datasetId, filePath) => {
    if (loading) return;
    setLoading(true);
    addAI({ reply: `Processing "${filePath}" from the archive…` });
    try {
      const r = await fetch(`${api_url}/api/uploads/${datasetId}/select-file`, {
        method: 'POST', headers: { 'Content-Type': 'application/json', ...getHeaders() },
        body: JSON.stringify({ file_path: filePath }),
      });
      const d = await r.json();
      if (!r.ok) { addAI({ reply: `⚠️ ${d.detail || 'Failed to process that file.'}` }); return; }
      await pollAndSelect(datasetId, filePath);
    } catch { addAI({ reply: '⚠️ Network error.' }); }
    finally { setLoading(false); }
  };

  const ask = async (q) => {
    const question = (q ?? input).trim();
    if (!question || loading) return;
    if (mode === 'compare') return runCompare();
    const history = messages.filter(m => m.reply).slice(-6).map(m => ({ role: m.role === 'user' ? 'user' : 'ai', text: m.reply }));
    setMessages(prev => [...prev, { role: 'user', reply: question }]);
    setInput('');
    setLoading(true);
    try {
      const r = await fetch(`${api_url}/api/ai/agent`, {
        method: 'POST', headers: { 'Content-Type': 'application/json', ...getHeaders() },
        body: JSON.stringify({ question, dataset_id: single?.id ?? null, history }),
      });
      const d = await r.json();
      if (r.ok) addAI({ reply: d.reply, steps: d.steps || [], artifacts: d.artifacts || [] });
      else addAI({ reply: `⚠️ ${d.detail || 'Request failed.'}` });
    } catch { addAI({ reply: '⚠️ Network error. Is the backend running?' }); }
    finally { setLoading(false); }
  };

  const runCompare = async () => {
    if (selected.length < 2 || loading) return;
    const names = datasets.filter(d => selected.includes(d.id)).map(d => d.name);
    setMessages(prev => [...prev, { role: 'user', reply: `Compare: ${names.join(', ')}` }]);
    setLoading(true);
    try {
      const r = await fetch(`${api_url}/api/ai/compare`, {
        method: 'POST', headers: { 'Content-Type': 'application/json', ...getHeaders() },
        body: JSON.stringify({ dataset_ids: selected }),
      });
      const d = await r.json();
      if (r.ok) addAI({ reply: d.reply, steps: d.steps || [], artifacts: d.artifacts || [] });
      else addAI({ reply: `⚠️ ${d.detail || 'Comparison failed.'}` });
    } catch { addAI({ reply: '⚠️ Network error during comparison.' }); }
    finally { setLoading(false); }
  };

  const collect = async (opt) => {
    setLoading(true);
    addAI({ reply: `Importing "${opt.dataset_name}" from ${String(opt.source_type).replace(/_/g, ' ')}… this can take a few seconds.` });
    try {
      const beforeRes = await fetch(`${api_url}/api/datasets`, { headers: getHeaders() });
      const beforeRaw = beforeRes.ok ? await beforeRes.json() : [];
      const before = Array.isArray(beforeRaw) ? beforeRaw : beforeRaw.data || [];
      const maxBefore = before.reduce((m, d) => Math.max(m, d.id), 0);
      const r = await fetch(`${api_url}/api/ingestion/trigger`, {
        method: 'POST', headers: { 'Content-Type': 'application/json', ...getHeaders() },
        body: JSON.stringify({ source_type: opt.source_type, dataset_name: opt.dataset_name, options: { indicator: opt.indicator } }),
      });
      if (!r.ok) { const e = await r.json().catch(() => ({})); addAI({ reply: `⚠️ Couldn't start import: ${e.detail || 'unknown error'}` }); setLoading(false); return; }
      let done = false;
      for (let i = 0; i < 20 && !done; i++) {
        await new Promise(res => setTimeout(res, 2500));
        const allRes = await fetch(`${api_url}/api/datasets`, { headers: getHeaders() });
        const allRaw = allRes.ok ? await allRes.json() : [];
        const all = Array.isArray(allRaw) ? allRaw : allRaw.data || [];
        const fresh = all.filter(d => d.id > maxBefore).sort((a, b) => b.id - a.id)[0];
        if (!fresh) continue;
        if (fresh.status === 'FAILED') {
          addAI({ reply: `⚠️ Couldn't import "${opt.dataset_name}" — the public source did not return usable tabular data or is temporarily unavailable.` });
          done = true;
          break;
        }
        if (fresh.status !== 'SUCCESS') continue;
        const ready = all.filter(x => x.status === 'SUCCESS');
        setDatasets(ready);
        setSelected(prev => (prev.includes(fresh.id) || prev.length >= MAX_COMPARE ? prev : [...prev, fresh.id]));
        addAI({ reply: `✅ Imported **${fresh.name}** (${fresh.row_count} rows) and selected it on the left — analyze it, or tick another to compare.` });
        done = true;
      }
      if (!done) addAI({ reply: `Still importing "${opt.dataset_name}" — it'll appear in the panel on the left shortly.` });
    } catch { addAI({ reply: '⚠️ Network error during import.' }); }
    finally { setLoading(false); }
  };

  const dlUrl = (u) => (u?.startsWith('http') ? u : `${api_url}${u}`);
  const shown = datasets.filter(d => d.name.toLowerCase().includes(dsFilter.toLowerCase()));

  return (
    <div style={{ padding: '22px 28px', maxWidth: 1180, margin: '0 auto' }}>
      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 14, marginBottom: 16 }}>
        <div style={{ width: 44, height: 44, borderRadius: 12, background: 'linear-gradient(135deg, var(--primary), var(--secondary))', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          <Sparkles size={22} color="white" />
        </div>
        <div>
          <h1 style={{ fontSize: 22, fontWeight: 800 }}>AI Data Assistant</h1>
          <p style={{ fontSize: 12, color: 'var(--text-secondary)', display: 'flex', alignItems: 'center', gap: 6 }}>
            <Globe size={13} /> Find · analyze · compare · visualize · export
          </p>
        </div>
      </div>

      <div style={{ display: 'flex', gap: 16, alignItems: 'flex-start' }}>
        {/* LEFT: dataset selection panel */}
        <div className="glass-card" style={{ width: 300, flexShrink: 0, border: '1px solid var(--border-color)', borderRadius: 14, background: 'rgba(255,255,255,0.02)', padding: 14, display: 'flex', flexDirection: 'column', gap: 10, maxHeight: '72vh' }}>
          <div style={{ fontSize: 13, fontWeight: 700, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}><Upload size={14} /> Ingest & Upload</span>
            <span style={{ fontSize: 11, color: selected.length ? '#7c4dff' : 'var(--text-secondary)' }}>{selected.length}/{MAX_COMPARE}</span>
          </div>
          {/* Upload your own file right here */}
          <input ref={uploadRef} type="file" accept=".csv,.xlsx,.xls,.pdf,.zip" style={{ display: 'none' }}
            onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) uploadFile(f); }} />
          <button onClick={() => uploadRef.current?.click()} disabled={loading}
            style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6, fontSize: 12, fontWeight: 600, padding: '8px', borderRadius: 8, cursor: 'pointer', background: 'rgba(124,77,255,0.12)', border: '1px dashed rgba(124,77,255,0.4)', color: '#b39dff' }}>
            <Upload size={13} /> Upload your file (CSV/Excel/PDF)
          </button>
          <div style={{ position: 'relative' }}>
            <Search size={13} style={{ position: 'absolute', left: 9, top: 9, color: 'var(--text-secondary)' }} />
            <input value={dsFilter} onChange={e => setDsFilter(e.target.value)} placeholder="Filter…" style={{ width: '100%', padding: '6px 8px 6px 28px', fontSize: 12, borderRadius: 8, background: 'rgba(0,0,0,0.3)', border: '1px solid var(--border-color)', color: 'var(--text-primary)' }} />
          </div>
          <div style={{ overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 5, flex: 1, minHeight: 80 }}>
            {shown.length === 0 && <div style={{ fontSize: 12, color: 'var(--text-secondary)', padding: '8px 2px' }}>No datasets yet — upload a file above, or ask the chat to find data.</div>}
            {shown.map(d => {
              const on = selected.includes(d.id);
              const disabled = !on && selected.length >= MAX_COMPARE;
              return (
                <label key={d.id} title={d.name} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '7px 9px', borderRadius: 8, cursor: disabled ? 'not-allowed' : 'pointer', background: on ? 'rgba(124,77,255,0.14)' : 'rgba(255,255,255,0.02)', border: `1px solid ${on ? 'rgba(124,77,255,0.4)' : 'var(--border-color)'}`, opacity: disabled ? 0.45 : 1 }}>
                  <input type="checkbox" checked={on} disabled={disabled} onChange={() => toggle(d.id)} style={{ accentColor: '#7c4dff' }} />
                  <span style={{ flex: 1, fontSize: 12, fontWeight: 600, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{d.name}</span>
                  <span style={{ fontSize: 10, color: 'var(--text-secondary)' }}>{d.row_count}</span>
                </label>
              );
            })}
          </div>
          {/* mode / action footer */}
          <div style={{ borderTop: '1px solid var(--border-color)', paddingTop: 10 }}>
            {mode === 'web' && <div style={{ fontSize: 11, color: 'var(--text-secondary)' }}>🌐 No dataset selected — I'll search public sources.</div>}
            {mode === 'single' && <div style={{ fontSize: 11, color: '#00e676', display: 'flex', alignItems: 'center', gap: 5 }}><CheckCircle2 size={13} /> Analyzing <b style={{ color: 'var(--text-primary)' }}>{single?.name}</b></div>}
            {mode === 'compare' && (
              <button onClick={runCompare} disabled={loading} className="btn btn-primary" style={{ width: '100%', height: 36, fontSize: 13, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6 }}>
                <GitCompare size={15} /> Compare {selected.length} datasets
              </button>
            )}
            {selected.length > 0 && <button onClick={() => setSelected([])} style={{ marginTop: 8, width: '100%', fontSize: 11, padding: '5px', borderRadius: 7, cursor: 'pointer', background: 'transparent', border: '1px solid var(--border-color)', color: 'var(--text-secondary)', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 5 }}><X size={12} /> Clear selection</button>}
          </div>
        </div>

        {/* RIGHT: chat */}
        <div style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column' }}>
          <div ref={scrollRef} className="glass-card" style={{ height: '58vh', overflowY: 'auto', padding: 18, display: 'flex', flexDirection: 'column', gap: 14, background: 'rgba(255,255,255,0.02)', border: '1px solid var(--border-color)', borderRadius: 14 }}>
            {messages.map((m, i) => (
              <div key={i} style={{ display: 'flex', justifyContent: m.role === 'user' ? 'flex-end' : 'flex-start' }}>
                <div style={{ maxWidth: '92%' }}>
                  {m.steps?.length > 0 && (
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 6 }}>
                      {m.steps.map((s, j) => {
                        const [I, label] = TOOL_META[s.tool] || [CheckCircle2, s.tool];
                        return <span key={j} style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 10, fontWeight: 600, padding: '2px 8px', borderRadius: 20, background: s.ok === false ? 'rgba(255,82,82,0.12)' : 'rgba(124,77,255,0.12)', color: s.ok === false ? '#ff5252' : '#b39dff', border: `1px solid ${s.ok === false ? 'rgba(255,82,82,0.3)' : 'rgba(124,77,255,0.3)'}` }}><I size={11} /> {label}</span>;
                      })}
                    </div>
                  )}
                  <div style={{ padding: '10px 14px', borderRadius: 12, fontSize: 13, lineHeight: 1.55, whiteSpace: 'pre-line', background: m.role === 'user' ? 'var(--primary)' : 'rgba(255,255,255,0.04)', color: m.role === 'user' ? '#fff' : 'var(--text-primary)', border: m.role === 'user' ? 'none' : '1px solid var(--border-color)' }}>{m.reply}</div>
                  {m.zip && (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 8 }}>
                      {m.zip.files.map(f => (
                        <button key={f} onClick={() => selectZipFile(m.zip.datasetId, f)} disabled={loading}
                          style={{ textAlign: 'left', fontSize: 12, padding: '8px 12px', borderRadius: 8, cursor: 'pointer', background: 'rgba(124,77,255,0.08)', border: '1px solid rgba(124,77,255,0.3)', color: 'var(--text-primary)' }}>
                          📄 {f}
                        </button>
                      ))}
                    </div>
                  )}
                  {m.artifacts?.map((a, j) => <Artifact key={j} a={a} onCollect={collect} onPick={(d) => setSelected([d.id])} dlUrl={dlUrl} navigate={navigate} />)}
                </div>
              </div>
            ))}
            {loading && <div style={{ display: 'flex', alignItems: 'center', gap: 8, color: 'var(--text-secondary)', fontSize: 12 }}><Loader size={14} className="spin" /> Working…</div>}
          </div>

          {suggestions.length > 0 && (
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', margin: '12px 0' }}>
              {suggestions.map(s => <button key={s} onClick={() => ask(s)} disabled={loading} style={{ fontSize: 12, padding: '6px 12px', borderRadius: 20, cursor: 'pointer', background: 'rgba(255,255,255,0.04)', border: '1px solid var(--border-color)', color: 'var(--text-secondary)' }}>{s}</button>)}
            </div>
          )}
          {mode === 'compare' && <div style={{ fontSize: 12, color: 'var(--text-secondary)', margin: '12px 0' }}>Comparing {selected.length} datasets — click <b>Compare</b> on the left, or ask anything to run it.</div>}

          <form onSubmit={(e) => { e.preventDefault(); ask(); }} style={{ display: 'flex', gap: 10 }}>
            <input value={input} onChange={(e) => setInput(e.target.value)}
              placeholder={mode === 'single' ? `Ask about "${single?.name}"…` : mode === 'compare' ? 'Press Enter to compare the selected datasets…' : "Ask for any data, e.g. 'population of India'…"}
              className="input-field" style={{ flex: 1, padding: '12px 16px', fontSize: 13, background: 'rgba(0,0,0,0.3)', borderRadius: 10 }} />
            <button type="submit" disabled={loading || (!input.trim() && mode !== 'compare')} className="btn btn-primary" style={{ width: 52, display: 'flex', justifyContent: 'center', alignItems: 'center', borderRadius: 10 }}><Send size={16} /></button>
          </form>
        </div>
      </div>
      <style>{`.spin{animation:spin 1s linear infinite}@keyframes spin{to{transform:rotate(360deg)}}`}</style>
    </div>
  );
}

function Chart({ c }) {
  const data = (c.labels || []).map((l, i) => ({ name: String(l), value: c.values?.[i] ?? 0 }));
  const tip = <Tooltip contentStyle={{ background: '#12131a', border: '1px solid var(--border-color)', borderRadius: 8 }} itemStyle={{ color: '#fff' }} labelStyle={{ color: '#fff' }} />;
  return (
    <ResponsiveContainer width="100%" height={240}>
      {c.chart_type === 'line' ? (
        <LineChart data={data}><CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" /><XAxis dataKey="name" stroke="var(--text-secondary)" fontSize={10} /><YAxis stroke="var(--text-secondary)" fontSize={10} />{tip}<Line type="monotone" dataKey="value" stroke="#7c4dff" strokeWidth={2} dot={{ fill: '#00e5ff' }} /></LineChart>
      ) : c.chart_type === 'pie' ? (
        <PieChart><Pie data={data} dataKey="value" nameKey="name" cx="50%" cy="50%" outerRadius={85} label={({ name, percent }) => `${String(name).slice(0, 12)} ${(percent * 100).toFixed(0)}%`}>{data.map((e, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}</Pie>{tip}</PieChart>
      ) : c.chart_type === 'scatter' ? (
        <ScatterChart><CartesianGrid stroke="rgba(255,255,255,0.06)" /><XAxis dataKey="name" name={c.x_column} stroke="var(--text-secondary)" fontSize={10} /><YAxis dataKey="value" name={c.y_column} stroke="var(--text-secondary)" fontSize={10} />{tip}<Scatter data={data} fill="#00e5ff" /></ScatterChart>
      ) : (
        <BarChart data={data}><CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" /><XAxis dataKey="name" stroke="var(--text-secondary)" fontSize={10} /><YAxis stroke="var(--text-secondary)" fontSize={10} />{tip}<Bar dataKey="value" radius={[4, 4, 0, 0]}>{data.map((e, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}</Bar></BarChart>
      )}
    </ResponsiveContainer>
  );
}

function Artifact({ a, onCollect, onPick, dlUrl, navigate }) {
  const box = { marginTop: 10, background: 'rgba(255,255,255,0.03)', border: '1px solid var(--border-color)', borderRadius: 10, padding: 12 };

  if (a.type === 'chart') return <div style={box}><div style={{ fontSize: 11, color: 'var(--text-secondary)', marginBottom: 6 }}>{a.chart.chart_type} · {a.chart.y_column || 'count'} by {a.chart.x_column}</div><Chart c={a.chart} /></div>;

  if (a.type === 'comparison') {
    return (
      <div style={box}>
        <div style={{ display: 'grid', gridTemplateColumns: `repeat(${Math.min(a.profiles.length, 3)}, 1fr)`, gap: 10, marginBottom: a.chart ? 12 : 0 }}>
          {a.profiles.map((p, i) => (
            <div key={i} style={{ background: 'rgba(124,77,255,0.06)', border: '1px solid var(--border-color)', borderRadius: 8, padding: 10 }}>
              <div style={{ fontSize: 12, fontWeight: 700, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }} title={p.name}>{p.name}</div>
              <div style={{ fontSize: 11, color: 'var(--text-secondary)', marginTop: 4 }}>{p.rows.toLocaleString()} rows · {p.columns} cols · Q{p.quality_score}</div>
              {p.metric?.avg != null && <div style={{ fontSize: 11, marginTop: 6 }}><span style={{ color: 'var(--text-secondary)' }}>avg {p.metric.metric}:</span> <b>{Number(p.metric.avg).toLocaleString(undefined, { maximumFractionDigits: 2 })}</b></div>}
            </div>
          ))}
        </div>
        {a.chart && <><div style={{ fontSize: 11, color: 'var(--text-secondary)', marginBottom: 4 }}>Average of each dataset's primary metric</div><Chart c={a.chart} /></>}
      </div>
    );
  }

  if (a.type === 'table') {
    const cols = a.columns || [];
    return (
      <div style={{ ...box, overflowX: 'auto' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
          <thead><tr>{cols.map(c => <th key={c} style={{ textAlign: 'left', padding: '6px 10px', borderBottom: '1px solid var(--border-color)', color: 'var(--text-secondary)' }}>{c}</th>)}</tr></thead>
          <tbody>{a.rows.slice(0, 12).map((r, i) => <tr key={i}>{cols.map(c => <td key={c} style={{ padding: '6px 10px', borderBottom: '1px solid rgba(255,255,255,0.04)' }}>{String(r[c])}</td>)}</tr>)}</tbody>
        </table>
        {a.rows.length > 12 && <div style={{ fontSize: 11, color: 'var(--text-secondary)', marginTop: 6 }}>Showing 12 of {a.rows.length} rows</div>}
      </div>
    );
  }

  if (a.type === 'summary') {
    const s = a.summary;
    return (
      <div style={box}>
        <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', marginBottom: 8 }}>
          <Stat label="Rows" value={s.rows} /><Stat label="Columns" value={s.columns} /><Stat label="Quality" value={`${s.quality_score}/100`} />
        </div>
        {Object.entries(s.column_types || {}).map(([t, cs]) => <div key={t} style={{ fontSize: 11, color: 'var(--text-secondary)', marginBottom: 2 }}><b style={{ color: 'var(--text-primary)' }}>{t}:</b> {cs.join(', ')}</div>)}
        {s.insights?.length > 0 && <ul style={{ marginTop: 8, paddingLeft: 18, fontSize: 12, lineHeight: 1.5 }}>{s.insights.slice(0, 5).map((ins, i) => <li key={i}>{ins.text}</li>)}</ul>}
      </div>
    );
  }

  if (a.type === 'export') return <a href={dlUrl(a.export.download_url)} target="_blank" rel="noreferrer" style={{ ...box, display: 'inline-flex', alignItems: 'center', gap: 8, textDecoration: 'none', color: '#00e676', fontSize: 13, fontWeight: 600 }}><Download size={16} /> Download {a.export.format}</a>;

  if (a.type === 'datasets') return <div style={box}>{a.datasets.slice(0, 8).map(d => <button key={d.id} onClick={() => onPick(d)} style={{ display: 'flex', width: '100%', justifyContent: 'space-between', padding: '8px 10px', marginBottom: 4, borderRadius: 8, cursor: 'pointer', background: 'rgba(124,77,255,0.06)', border: '1px solid var(--border-color)', color: 'var(--text-primary)', fontSize: 12 }}><span>{d.name}</span><span style={{ color: 'var(--text-secondary)', fontSize: 11 }}>{d.rows} rows →</span></button>)}{a.datasets.length === 0 && <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>No datasets yet.</div>}</div>;

  if (a.type === 'ingest_options') {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginTop: 10 }}>
        {a.options.map((o, i) => (
          <div key={i} style={{ background: 'rgba(124,77,255,0.08)', border: '1px solid rgba(124,77,255,0.3)', borderRadius: 10, padding: 12 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
              <span style={{ fontSize: 9, fontWeight: 800, color: '#fff', textTransform: 'uppercase', background: 'linear-gradient(135deg,#7c4dff,#00e5ff)', padding: '2px 8px', borderRadius: 4 }}>{String(o.source_type).replace(/_/g, ' ')}</span>
              {String(o.requires_key) === 'true' && <span style={{ fontSize: 9, color: '#ffea00' }}>🔑 key required</span>}
            </div>
            <div style={{ fontSize: 13, fontWeight: 700, color: '#fff' }}>{o.dataset_name}</div>
            {o.description && <div style={{ fontSize: 11, color: 'var(--text-secondary)', margin: '4px 0' }}>{o.description}</div>}
            {String(o.requires_key) === 'true'
              ? <button onClick={() => navigate('/settings')} style={{ marginTop: 4, width: '100%', height: 32, fontSize: 12, borderRadius: 8, cursor: 'pointer', background: 'rgba(255,234,0,0.15)', border: '1px solid rgba(255,234,0,0.3)', color: '#ffea00', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6 }}><Key size={13} /> Connect API key</button>
              : <button onClick={() => onCollect(o)} className="btn btn-primary" style={{ marginTop: 4, width: '100%', height: 32, fontSize: 12, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6 }}><Database size={13} /> Collect & Ingest</button>}
          </div>
        ))}
      </div>
    );
  }
  return null;
}

function Stat({ label, value }) {
  return <div><div style={{ fontSize: 18, fontWeight: 800 }}>{value}</div><div style={{ fontSize: 10, color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.5px' }}>{label}</div></div>;
}
