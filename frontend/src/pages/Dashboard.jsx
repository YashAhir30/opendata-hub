import React, { useEffect, useState, useRef } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import {
  Play,
  Send,
  Sparkles,
  Table,
  BarChart3,
  Lightbulb,
  ChevronRight,
  Code,
  ArrowLeft,
  ChevronsLeft,
  ChevronsRight,
  Database
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';

// Import Recharts
import {
  BarChart, Bar,
  LineChart, Line,
  ScatterChart, Scatter,
  PieChart, Pie,
  XAxis, YAxis,
  CartesianGrid, Tooltip,
  ResponsiveContainer, Cell,
  AreaChart, Area,
  RadarChart, Radar,
  PolarGrid, PolarAngleAxis, PolarRadiusAxis,
  ComposedChart
} from 'recharts';

export default function Dashboard() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { getHeaders, api_url } = useAuth();

  const [dataset, setDataset] = useState(null);
  const [columns, setColumns] = useState([]);
  const [activeTab, setActiveTab] = useState('visualizer'); // 'visualizer', 'grid', 'insights'
  const [loading, setLoading] = useState(true);

  // 1. Chart Builder states
  const [suggestions, setSuggestions] = useState([]);
  const [chartType, setChartType] = useState('bar'); // 'bar', 'line', 'scatter', 'pie'
  const [xCol, setXCol] = useState('');
  const [yCol, setYCol] = useState('');
  const [agg, setAgg] = useState('');
  const [chartData, setChartData] = useState(null);
  const [chartLoading, setChartLoading] = useState(false);

  // 2. Data Grid states
  const [gridData, setGridData] = useState(null);
  const [gridPage, setGridPage] = useState(1);
  const [gridSortBy, setGridSortBy] = useState('');
  const [gridSortOrder, setGridSortOrder] = useState('asc');
  const [gridLoading, setGridLoading] = useState(false);

  // 3. Insights states
  const [insights, setInsights] = useState([]);

  // 4. AI Chat states
  const [messages, setMessages] = useState([]);
  const [question, setQuestion] = useState('');
  const [chatLoading, setChatLoading] = useState(false);
  const chatEndRef = useRef(null);

  const fetchBaseInfo = async () => {
    try {
      const [dsRes, colsRes, sugRes, insRes] = await Promise.all([
        fetch(`${api_url}/api/datasets/${id}`, { headers: getHeaders() }),
        fetch(`${api_url}/api/datasets/${id}/columns`, { headers: getHeaders() }),
        fetch(`${api_url}/api/datasets/${id}/visualizations`, { headers: getHeaders() }),
        fetch(`${api_url}/api/ai/insights/${id}`, { headers: getHeaders() })
      ]);

      if (dsRes.ok) setDataset(await dsRes.json());
      if (colsRes.ok) {
        const colsData = await colsRes.json();
        setColumns(colsData);
        if (colsData.length > 0) {
          setXCol(colsData[0].column_name);
          const numCols = colsData.filter(c => c.data_type === 'NUMERIC');
          if (numCols.length > 0) {
            setYCol(numCols[0].column_name);
          }
        }
      }
      if (sugRes.ok) setSuggestions(await sugRes.json());
      if (insRes.ok) setInsights(await insRes.json());
    } catch (err) {
      console.error("Failed to load dashboard parameters:", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchBaseInfo();
    // Default chat greetings
    setMessages([
      {
        role: 'system',
        text: "Hi! I am your Antigravity AI Assistant. Ask me questions about this dataset, like: \n- *'average sales by category'*\n- *'highest population country'*\n- *'total row count'*"
      }
    ]);
  }, [id]);

  // Load Chart Data
  const handleGenerateChart = async (customConfig = null) => {
    setChartLoading(true);
    const config = customConfig || {
      chart_type: chartType,
      x_column: xCol,
      y_column: yCol || null,
      aggregation: agg || null
    };

    try {
      const res = await fetch(`${api_url}/api/datasets/${id}/visualizations`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...getHeaders()
        },
        body: JSON.stringify(config)
      });
      if (res.ok) {
        const data = await res.json();
        setChartData(data);
      }
    } catch (err) {
      console.error("Failed to fetch visualization aggregated data:", err);
    } finally {
      setChartLoading(false);
    }
  };

  // Auto-fill chart details from suggestion click
  const applySuggestion = (sug) => {
    setChartType(sug.chart_type);
    setXCol(sug.x_column);
    setYCol(sug.y_column || '');
    setAgg(sug.aggregation || '');
    handleGenerateChart({
      chart_type: sug.chart_type,
      x_column: sug.x_column,
      y_column: sug.y_column || null,
      aggregation: sug.aggregation || null
    });
  };

  // Trigger chart loading once base info columns loaded
  useEffect(() => {
    if (columns.length > 0) {
      handleGenerateChart();
    }
  }, [columns]);

  // Fetch paginated Grid records
  const fetchGridRecords = async () => {
    setGridLoading(true);
    try {
      const params = new URLSearchParams({
        page: gridPage,
        page_size: 20
      });
      if (gridSortBy) {
        params.append('sort_by', gridSortBy);
        params.append('sort_order', gridSortOrder);
      }

      const res = await fetch(`${api_url}/api/datasets/${id}/records?${params.toString()}`, {
        headers: getHeaders()
      });
      if (res.ok) {
        setGridData(await res.json());
      }
    } catch (err) {
      console.error("Failed to load grid records:", err);
    } finally {
      setGridLoading(false);
    }
  };

  useEffect(() => {
    if (activeTab === 'grid') {
      fetchGridRecords();
    }
  }, [activeTab, gridPage, gridSortBy, gridSortOrder]);

  const handleSort = (colName) => {
    if (gridSortBy === colName) {
      setGridSortOrder(gridSortOrder === 'asc' ? 'desc' : 'asc');
    } else {
      setGridSortBy(colName);
      setGridSortOrder('asc');
    }
    setGridPage(1);
  };

  // Scroll chat window to bottom
  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  // Submit AI Question
  const handleAskAI = async (e) => {
    e.preventDefault();
    if (!question.trim()) return;

    const userPrompt = question;
    setMessages(prev => [...prev, { role: 'user', text: userPrompt }]);
    setQuestion('');
    setChatLoading(true);

    try {
      const res = await fetch(`${api_url}/api/ai/query`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...getHeaders()
        },
        body: JSON.stringify({
          dataset_id: parseInt(id),
          question: userPrompt
        })
      });

      if (res.ok) {
        const data = await res.json();
        setMessages(prev => [...prev, {
          role: 'ai',
          text: data.explanation,
          sql: data.generated_query,
          rows: data.result
        }]);
      } else {
        const err = await res.json();
        setMessages(prev => [...prev, {
          role: 'ai',
          text: `Error: ${err.detail || 'Could not query AI provider.'}`
        }]);
      }
    } catch (err) {
      setMessages(prev => [...prev, { role: 'ai', text: 'Network connection failed.' }]);
    } finally {
      setChatLoading(false);
    }
  };

  // Handle click to ingest from chatbot options
  const handleIngestFromChat = async (params) => {
    setChatLoading(true);
    setMessages(prev => [...prev, { role: 'ai', text: `Initiating background collection for "${params.dataset_name}"...` }]);
    try {
      const res = await fetch(`${api_url}/api/ingestion/trigger`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...getHeaders()
        },
        body: JSON.stringify({
          source_type: params.source_type,
          dataset_name: params.dataset_name,
          options: {
            indicator: params.indicator
          }
        })
      });
      if (res.ok) {
        setMessages(prev => [...prev, {
          role: 'ai',
          text: `Successfully triggered collection for "${params.dataset_name}" from trusted public sources!\n\nRedirecting you to the Dataset Explorer to track progress...`
        }]);
        setTimeout(() => {
          navigate('/datasets');
        }, 3000);
      } else {
        const err = await res.json();
        setMessages(prev => [...prev, {
          role: 'ai',
          text: `Failed to trigger ingestion: ${err.detail || 'Unknown error'}`
        }]);
      }
    } catch (err) {
      setMessages(prev => [...prev, { role: 'ai', text: 'Network connection failed.' }]);
    } finally {
      setChatLoading(false);
    }
  };

  // Chat message parsing/custom rendering helper
  const renderMessageText = (msg) => {
    const text = msg.text;
    const parts = [];
    const regex = /\[INGEST_OPTION:([^\]]+)\]/g;
    let lastIndex = 0;
    let match;

    while ((match = regex.exec(text)) !== null) {
      const textBefore = text.substring(lastIndex, match.index);
      if (textBefore) {
        parts.push({ type: 'text', content: textBefore });
      }
      const paramsStr = match[1];
      const params = Object.fromEntries(new URLSearchParams(paramsStr));
      parts.push({ type: 'ingest_card', params });
      lastIndex = regex.lastIndex;
    }

    const textAfter = text.substring(lastIndex);
    if (textAfter) {
      parts.push({ type: 'text', content: textAfter });
    }

    if (parts.length === 0) {
      return (
        <p style={{
          fontSize: 13,
          lineHeight: 1.4,
          whiteSpace: 'pre-line',
          color: msg.role === 'system' ? 'var(--info)' : 'var(--text-primary)'
        }}>{text}</p>
      );
    }

    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        {parts.map((part, index) => {
          if (part.type === 'text') {
            return (
              <p key={index} style={{
                fontSize: 13,
                lineHeight: 1.4,
                whiteSpace: 'pre-line',
                color: msg.role === 'system' ? 'var(--info)' : 'var(--text-primary)'
              }}>{part.content}</p>
            );
          } else {
            return (
              <div key={index} className="glass-card" style={{
                background: 'rgba(124, 77, 255, 0.08)',
                border: '1px solid rgba(124, 77, 255, 0.3)',
                padding: 16,
                borderRadius: 8,
                display: 'flex',
                flexDirection: 'column',
                gap: 12,
                marginTop: 8,
                marginBottom: 8
              }}>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <span style={{
                      fontSize: 9, fontWeight: 800, color: 'white', textTransform: 'uppercase',
                      background: 'linear-gradient(135deg, #7c4dff, #00e5ff)',
                      padding: '2px 8px', borderRadius: 4, letterSpacing: '0.5px'
                    }}>{(part.params.source_type || 'SOURCE').replace('_', ' ')}</span>
                    {String(part.params.requires_key).toLowerCase() === 'true' && (
                      <span style={{ fontSize: 9, fontWeight: 700, color: '#ffea00', background: 'rgba(255,234,0,0.1)', padding: '2px 6px', borderRadius: 4 }}>🔑 API Key Required</span>
                    )}
                  </div>
                  <h4 style={{ fontSize: 13, fontWeight: 800, color: 'white', marginTop: 4 }}>{part.params.dataset_name}</h4>
                  {part.params.description && (
                    <p style={{ fontSize: 11, color: 'var(--text-secondary)', lineHeight: 1.3 }}>{part.params.description}</p>
                  )}
                  <p style={{ fontSize: 10, color: 'rgba(255,255,255,0.3)' }}>Indicator: {part.params.indicator}</p>
                </div>
                {String(part.params.requires_key).toLowerCase() === 'true' ? (
                  <button
                    className="btn"
                    style={{ width: '100%', padding: '8px 12px', fontSize: 12, height: 32, display: 'flex', justifyContent: 'center', alignItems: 'center', background: 'rgba(255,234,0,0.15)', border: '1px solid rgba(255,234,0,0.3)', color: '#ffea00' }}
                    onClick={() => navigate('/settings')}
                  >
                    Connect API Key in Settings →
                  </button>
                ) : (
                  <button
                    className="btn btn-primary"
                    style={{ width: '100%', padding: '8px 12px', fontSize: 12, height: 32, display: 'flex', justifyContent: 'center', alignItems: 'center' }}
                    onClick={() => handleIngestFromChat(part.params)}
                  >
                    Collect & Ingest Now
                  </button>
                )}
              </div>
            );
          }
        })}
      </div>
    );
  };

  // Recharts Helper styling
  const renderChartGraphic = () => {
    if (!chartData || !chartData.labels) return null;

    // Transform labels & values to Recharts expected layout
    const data = chartData.labels.map((lbl, idx) => ({
      name: String(lbl),
      value: chartData.values[idx] || 0
    }));

    const COLORS = ['#7c4dff', '#00e5ff', '#8c52ff', '#00e676', '#ffea00', '#00b0ff', '#ff1744'];

    const renderGradients = () => (
      <defs>
        <linearGradient id="barGradient" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#7c4dff" stopOpacity={0.9} />
          <stop offset="100%" stopColor="#00e5ff" stopOpacity={0.4} />
        </linearGradient>
        <linearGradient id="areaGradient" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#00e5ff" stopOpacity={0.6} />
          <stop offset="100%" stopColor="#00e5ff" stopOpacity={0.0} />
        </linearGradient>
        <linearGradient id="composedBarGradient" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#8c52ff" stopOpacity={0.9} />
          <stop offset="100%" stopColor="#ff1744" stopOpacity={0.4} />
        </linearGradient>
        <linearGradient id="radarGradient" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#ffea00" stopOpacity={0.5} />
          <stop offset="100%" stopColor="#ff1744" stopOpacity={0.1} />
        </linearGradient>
      </defs>
    );

    if (chartData.config.chart_type === 'line') {
      return (
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 20, right: 30, left: 20, bottom: 20 }}>
            {renderGradients()}
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
            <XAxis dataKey="name" stroke="var(--text-secondary)" fontSize={11} />
            <YAxis stroke="var(--text-secondary)" fontSize={11} />
            <Tooltip contentStyle={{ background: '#12131a', borderColor: 'var(--border-color)', borderRadius: 8, color: 'white' }} itemStyle={{ color: '#fff' }} labelStyle={{ color: '#fff' }} />
            <Line type="monotone" dataKey="value" stroke="#7c4dff" strokeWidth={3} dot={{ fill: '#00e5ff', strokeWidth: 1 }} />
          </LineChart>
        </ResponsiveContainer>
      );
    }

    if (chartData.config.chart_type === 'area') {
      return (
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data} margin={{ top: 20, right: 30, left: 20, bottom: 20 }}>
            {renderGradients()}
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
            <XAxis dataKey="name" stroke="var(--text-secondary)" fontSize={11} />
            <YAxis stroke="var(--text-secondary)" fontSize={11} />
            <Tooltip contentStyle={{ background: '#12131a', borderColor: 'var(--border-color)', borderRadius: 8, color: 'white' }} itemStyle={{ color: '#fff' }} labelStyle={{ color: '#fff' }} />
            <Area type="monotone" dataKey="value" stroke="#00e5ff" fill="url(#areaGradient)" strokeWidth={2} />
          </AreaChart>
        </ResponsiveContainer>
      );
    }

    if (chartData.config.chart_type === 'pie') {
      return (
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie
              data={data}
              cx="50%"
              cy="50%"
              labelLine={false}
              label={({ name, percent }) => `${name.substring(0, 15)} (${(percent * 100).toFixed(0)}%)`}
              outerRadius={90}
              fill="#8884d8"
              dataKey="value"
            >
              {data.map((entry, index) => (
                <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
              ))}
            </Pie>
            <Tooltip contentStyle={{ background: '#12131a', borderColor: 'var(--border-color)', borderRadius: 8, color: 'white' }} itemStyle={{ color: '#fff' }} labelStyle={{ color: '#fff' }} />
          </PieChart>
        </ResponsiveContainer>
      );
    }

    if (chartData.config.chart_type === 'radar') {
      return (
        <ResponsiveContainer width="100%" height="100%">
          <RadarChart cx="50%" cy="50%" outerRadius="80%" data={data}>
            {renderGradients()}
            <PolarGrid stroke="rgba(255,255,255,0.05)" />
            <PolarAngleAxis dataKey="name" stroke="var(--text-secondary)" fontSize={9} />
            <PolarRadiusAxis stroke="var(--text-secondary)" fontSize={9} />
            <Radar name="Value" dataKey="value" stroke="#ffea00" fill="url(#radarGradient)" fillOpacity={0.6} />
            <Tooltip contentStyle={{ background: '#12131a', borderColor: 'var(--border-color)', borderRadius: 8, color: 'white' }} itemStyle={{ color: '#fff' }} labelStyle={{ color: '#fff' }} />
          </RadarChart>
        </ResponsiveContainer>
      );
    }

    if (chartData.config.chart_type === 'composed') {
      return (
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={data} margin={{ top: 20, right: 30, left: 20, bottom: 20 }}>
            {renderGradients()}
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
            <XAxis dataKey="name" stroke="var(--text-secondary)" fontSize={11} />
            <YAxis stroke="var(--text-secondary)" fontSize={11} />
            <Tooltip contentStyle={{ background: '#12131a', borderColor: 'var(--border-color)', borderRadius: 8, color: 'white' }} itemStyle={{ color: '#fff' }} labelStyle={{ color: '#fff' }} />
            <Bar dataKey="value" fill="url(#composedBarGradient)" radius={[4, 4, 0, 0]} />
            <Line type="monotone" dataKey="value" stroke="#00e676" strokeWidth={3} dot={{ fill: '#ffea00', strokeWidth: 1 }} />
          </ComposedChart>
        </ResponsiveContainer>
      );
    }

    if (chartData.config.chart_type === 'scatter') {
      return (
        <ResponsiveContainer width="100%" height="100%">
          <ScatterChart margin={{ top: 20, right: 30, left: 20, bottom: 20 }}>
            <CartesianGrid stroke="rgba(255,255,255,0.05)" />
            <XAxis dataKey="name" stroke="var(--text-secondary)" name={chartData.config.x_column} fontSize={11} />
            <YAxis stroke="var(--text-secondary)" dataKey="value" name={chartData.config.y_column} fontSize={11} />
            <Tooltip cursor={{ strokeDasharray: '3 3' }} contentStyle={{ background: '#12131a', borderColor: 'var(--border-color)', borderRadius: 8, color: 'white' }} itemStyle={{ color: '#fff' }} labelStyle={{ color: '#fff' }} />
            <Scatter name="Points" data={data} fill="var(--secondary)" />
          </ScatterChart>
        </ResponsiveContainer>
      );
    }

    // Default: Bar Chart (Multi-colored)
    return (
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 20, right: 30, left: 20, bottom: 20 }}>
          {renderGradients()}
          <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
          <XAxis dataKey="name" stroke="var(--text-secondary)" fontSize={11} />
          <YAxis stroke="var(--text-secondary)" fontSize={11} />
          <Tooltip contentStyle={{ background: '#12131a', borderColor: 'var(--border-color)', borderRadius: 8, color: 'white' }} itemStyle={{ color: '#fff' }} labelStyle={{ color: '#fff' }} />
          <Bar dataKey="value" fill="url(#barGradient)" radius={[4, 4, 0, 0]}>
            {data.map((entry, index) => (
              <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    );
  };

  if (loading) {
    return (
      <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '50vh' }}>
        <div className="spinner" />
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20, height: 'calc(100vh - 120px)' }}>
      {/* Mini Title Page */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
        <button className="btn btn-secondary" onClick={() => navigate(`/datasets/${id}`)} style={{ padding: 8 }}>
          <ArrowLeft size={16} />
        </button>
        <div>
          <h2 style={{ fontSize: 20, fontWeight: 800 }}>{dataset?.name}</h2>
          <p style={{ fontSize: 11, color: 'var(--text-secondary)' }}>Interactive Workspace & Conversational AI Agent</p>
        </div>
      </div>

      {/* Dual Panel Workspace Layout */}
      <div style={{
        display: 'flex',
        gap: 24,
        flexGrow: 1,
        height: '100%',
        minHeight: 0
      }}>
        {/* Left Side: Builder and Grid (60% width) */}
        <div className="glass-card" style={{
          width: '60%',
          display: 'flex',
          flexDirection: 'column',
          gap: 20,
          padding: 20,
          height: '100%',
          minHeight: 0
        }}>
          {/* Navigation tabs */}
          <div style={{
            display: 'flex',
            borderBottom: '1px solid var(--border-color)',
            paddingBottom: 8,
            gap: 16
          }}>
            <TabButton active={activeTab === 'visualizer'} onClick={() => setActiveTab('visualizer')} label="Chart Visualizer" icon={<BarChart3 size={16} />} />
            <TabButton active={activeTab === 'grid'} onClick={() => setActiveTab('grid')} label="Database Table" icon={<Table size={16} />} />
            <TabButton active={activeTab === 'insights'} onClick={() => setActiveTab('insights')} label="Data Insights" icon={<Lightbulb size={16} />} />
          </div>

          <div style={{ flexGrow: 1, minHeight: 0, overflowY: 'auto' }}>
            {/* Visualizer Tab */}
            {activeTab === 'visualizer' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
                {/* Suggestions List */}
                {suggestions.length > 0 && (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                    <p style={{ fontSize: 11, color: 'var(--text-secondary)', fontWeight: 600 }}>Quick Visualizations Suggestions:</p>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                      {suggestions.map(s => (
                        <button key={s.id} onClick={() => applySuggestion(s)} className="btn btn-secondary" style={{ padding: '6px 12px', fontSize: 11 }}>
                          <span>{s.title}</span>
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                {/* Configuration form & Plot */}
                <div style={{
                  display: 'flex',
                  gap: 20
                }}>
                  {/* Form */}
                  <div style={{
                    width: '35%',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 12,
                    background: 'rgba(0,0,0,0.1)',
                    padding: 16,
                    borderRadius: 'var(--radius-md)',
                    border: '1px solid var(--border-color)'
                  }}>
                    <div className="form-group" style={{ marginBottom: 0 }}>
                      <label className="form-label" style={{ fontSize: 11 }}>Chart Type</label>
                      <select value={chartType} onChange={e => setChartType(e.target.value)} className="input-field" style={{ padding: 8, fontSize: 12, background: 'rgba(0,0,0,0.2)' }}>
                        <option value="bar">Bar Chart</option>
                        <option value="line">Line Chart</option>
                        <option value="area">Area Chart</option>
                        <option value="scatter">Scatter Plot</option>
                        <option value="pie">Pie Chart</option>
                        <option value="radar">Radar Chart</option>
                        <option value="composed">Composed (Bar + Line)</option>
                      </select>
                    </div>

                    <div className="form-group" style={{ marginBottom: 0 }}>
                      <label className="form-label" style={{ fontSize: 11 }}>X-Axis Column</label>
                      <select value={xCol} onChange={e => setXCol(e.target.value)} className="input-field" style={{ padding: 8, fontSize: 12, background: 'rgba(0,0,0,0.2)' }}>
                        {columns.map(c => <option key={c.id} value={c.column_name}>{c.original_column_name}</option>)}
                      </select>
                    </div>

                    <div className="form-group" style={{ marginBottom: 0 }}>
                      <label className="form-label" style={{ fontSize: 11 }}>Y-Axis Column</label>
                      <select value={yCol} onChange={e => setYCol(e.target.value)} className="input-field" style={{ padding: 8, fontSize: 12, background: 'rgba(0,0,0,0.2)' }}>
                        <option value="">None (Count only)</option>
                        {columns.filter(c => c.data_type === 'NUMERIC').map(c => <option key={c.id} value={c.column_name}>{c.original_column_name}</option>)}
                      </select>
                    </div>

                    <div className="form-group" style={{ marginBottom: 0 }}>
                      <label className="form-label" style={{ fontSize: 11 }}>Aggregation Function</label>
                      <select value={agg} onChange={e => setAgg(e.target.value)} className="input-field" style={{ padding: 8, fontSize: 12, background: 'rgba(0,0,0,0.2)' }}>
                        <option value="">None (Raw rows)</option>
                        <option value="COUNT">COUNT</option>
                        <option value="SUM">SUM</option>
                        <option value="AVG">AVERAGE</option>
                        <option value="MIN">MIN</option>
                        <option value="MAX">MAX</option>
                      </select>
                    </div>

                    <button className="btn btn-primary" onClick={() => handleGenerateChart()} style={{ width: '100%', padding: 8, fontSize: 12, height: 36 }}>
                      Generate Plot
                    </button>
                  </div>

                  {/* Render area */}
                  <div style={{
                    flexGrow: 1,
                    background: 'rgba(0, 0, 0, 0.2)',
                    border: '1px solid var(--border-color)',
                    borderRadius: 'var(--radius-md)',
                    height: 280,
                    padding: 16,
                    position: 'relative'
                  }}>
                    {chartLoading ? (
                      <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '100%' }}>
                        <div className="spinner" />
                      </div>
                    ) : chartData ? (
                      renderChartGraphic()
                    ) : (
                      <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '100%', color: 'var(--text-secondary)' }}>
                        Configure builder variables to render chart.
                      </div>
                    )}
                  </div>
                </div>
              </div>
            )}

            {/* Grid Tab */}
            {activeTab === 'grid' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                {gridLoading ? (
                  <div style={{ display: 'flex', justifyContent: 'center', padding: '40px 0' }}>
                    <div className="spinner" />
                  </div>
                ) : gridData && gridData.records ? (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <div className="data-table-container" style={{ maxHeight: 320, overflowY: 'auto' }}>
                      <table className="data-table">
                        <thead>
                          <tr>
                            {gridData.headers.map(h => (
                              <th key={h} onClick={() => handleSort(h)} style={{ cursor: 'pointer', whiteSpace: 'nowrap' }}>
                                <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                                  <span>{h}</span>
                                  {gridSortBy === h && (
                                    <span style={{ fontSize: 10 }}>{gridSortOrder === 'asc' ? '▲' : '▼'}</span>
                                  )}
                                </div>
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {gridData.records.map((row, idx) => (
                            <tr key={idx}>
                              {gridData.headers.map(h => (
                                <td key={h}>{String(row[h] !== null ? row[h] : '')}</td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>

                    {/* Pagination Controls */}
                    <div style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      fontSize: 12,
                      color: 'var(--text-secondary)'
                    }}>
                      <span>
                        Showing Page {gridPage} of {Math.ceil(gridData.total_records / 20)} ({gridData.total_records.toLocaleString()} total rows)
                      </span>
                      <div style={{ display: 'flex', gap: 8 }}>
                        <button
                          disabled={gridPage === 1}
                          onClick={() => setGridPage(p => Math.max(1, p - 1))}
                          className="btn btn-secondary"
                          style={{ padding: 6 }}
                        >
                          <ChevronsLeft size={16} />
                        </button>
                        <button
                          disabled={gridPage * 20 >= gridData.total_records}
                          onClick={() => setGridPage(p => p + 1)}
                          className="btn btn-secondary"
                          style={{ padding: 6 }}
                        >
                          <ChevronsRight size={16} />
                        </button>
                      </div>
                    </div>
                  </div>
                ) : (
                  <div style={{ textAlign: 'center', padding: '40px 0', color: 'var(--text-muted)' }}>
                    No database records returned.
                  </div>
                )}
              </div>
            )}

            {/* Insights Tab */}
            {activeTab === 'insights' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                {insights.length === 0 ? (
                  <div style={{ color: 'var(--text-muted)', textAlign: 'center', padding: '20px 0' }}>
                    No automated insights discovered for this dataset.
                  </div>
                ) : (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    {insights.map((ins) => (
                      <div key={ins.id} style={{
                        background: 'rgba(255, 255, 255, 0.02)',
                        border: '1px solid var(--border-color)',
                        borderRadius: 'var(--radius-md)',
                        padding: 16,
                        display: 'flex',
                        gap: 12
                      }}>
                        <div style={{
                          background: 'rgba(0,229,255,0.05)',
                          color: 'var(--secondary)',
                          padding: 8,
                          borderRadius: 'var(--radius-sm)',
                          height: 34,
                          display: 'flex',
                          alignItems: 'center'
                        }}><Lightbulb size={18} /></div>
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                          <span style={{ fontSize: 10, fontWeight: 700, textTransform: 'uppercase', color: 'var(--text-muted)' }}>{ins.insight_type}</span>
                          <p style={{ fontSize: 13, lineHeight: 1.4 }}>{ins.insight_text}</p>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>

        {/* Right Side: AI Conversational chat (40% width) */}
        <div className="glass-card" style={{
          width: '40%',
          display: 'flex',
          flexDirection: 'column',
          gap: 16,
          padding: 20,
          height: '100%',
          minHeight: 0
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, paddingBottom: 12, borderBottom: '1px solid var(--border-color)' }}>
            <Sparkles size={20} color="var(--primary)" />
            <h3 style={{ fontSize: 16, fontWeight: 700 }}>Conversational AI Agent</h3>
          </div>

          {/* Messages list */}
          <div style={{
            flexGrow: 1,
            overflowY: 'auto',
            display: 'flex',
            flexDirection: 'column',
            gap: 16,
            paddingRight: 4,
            minHeight: 0
          }}>
            {messages.map((msg, idx) => (
              <div key={idx} style={{
                display: 'flex',
                justifyContent: msg.role === 'user' ? 'flex-end' : 'flex-start',
                width: '100%'
              }}>
                <div style={{
                  maxWidth: '85%',
                  background: msg.role === 'user' ? 'var(--primary)' :
                               msg.role === 'system' ? 'rgba(0, 176, 255, 0.05)' : 'rgba(255,255,255,0.03)',
                  border: msg.role === 'user' ? '1px solid transparent' :
                          msg.role === 'system' ? '1px solid rgba(0, 176, 255, 0.15)' : '1px solid var(--border-color)',
                  borderRadius: 'var(--radius-md)',
                  padding: '12px 16px',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 10
                }}>
                  {renderMessageText(msg)}

                  {/* Collapsible query tools details */}
                  {msg.sql && (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 6, borderTop: '1px solid rgba(255,255,255,0.08)', paddingTop: 8 }}>
                      <details style={{ fontSize: 11, color: 'var(--text-secondary)' }}>
                        <summary style={{ cursor: 'pointer', fontWeight: 600, display: 'flex', alignItems: 'center', gap: 6 }}>
                          <Code size={12} />
                          <span>Show generated SQL Query</span>
                        </summary>
                        <pre style={{
                          background: 'rgba(0,0,0,0.3)',
                          padding: 8,
                          borderRadius: 'var(--radius-sm)',
                          marginTop: 6,
                          overflowX: 'auto',
                          fontFamily: 'monospace',
                          fontSize: 10,
                          color: '#e2e8f0'
                        }}>{msg.sql}</pre>
                      </details>

                      {msg.rows && msg.rows.length > 0 && (
                        <details style={{ fontSize: 11, color: 'var(--text-secondary)' }}>
                          <summary style={{ cursor: 'pointer', fontWeight: 600, display: 'flex', alignItems: 'center', gap: 6 }}>
                            <Database size={12} />
                            <span>Show query output table</span>
                          </summary>
                          <div style={{ overflowX: 'auto', marginTop: 6, background: 'rgba(0,0,0,0.2)', borderRadius: 'var(--radius-sm)' }}>
                            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 10 }}>
                              <thead>
                                <tr style={{ borderBottom: '1px solid rgba(255,255,255,0.1)' }}>
                                  {Object.keys(msg.rows[0]).map(k => (
                                    <th key={k} style={{ padding: '6px 8px', textAlign: 'left', color: 'var(--text-secondary)' }}>{k}</th>
                                  ))}
                                </tr>
                              </thead>
                              <tbody>
                                {msg.rows.slice(0, 5).map((row, r_idx) => (
                                  <tr key={r_idx} style={{ borderBottom: '1px solid rgba(255,255,255,0.05)' }}>
                                    {Object.values(row).map((val, c_idx) => (
                                      <td key={c_idx} style={{ padding: '6px 8px' }}>{String(val !== null ? val : '')}</td>
                                    ))}
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                            {msg.rows.length > 5 && (
                              <div style={{ padding: 4, fontSize: 8, color: 'var(--text-muted)', textAlign: 'center' }}>
                                Showing top 5 of {msg.rows.length} result rows.
                              </div>
                            )}
                          </div>
                        </details>
                      )}
                    </div>
                  )}
                </div>
              </div>
            ))}

            {chatLoading && (
              <div style={{ display: 'flex', justifyContent: 'flex-start' }}>
                <div style={{
                  background: 'rgba(255,255,255,0.02)',
                  border: '1px solid var(--border-color)',
                  borderRadius: 'var(--radius-md)',
                  padding: '12px 16px',
                  display: 'flex',
                  alignItems: 'center',
                  gap: 8
                }}>
                  <div className="spinner" style={{ width: 14, height: 14 }} />
                  <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>Generating answer...</span>
                </div>
              </div>
            )}
            <div ref={chatEndRef} />
          </div>

          {/* Quick Questions suggestions */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
              <QuestionBadge onClick={() => setQuestion("count matching rows")} label="Row Count" />
              <QuestionBadge onClick={() => setQuestion("highest average value")} label="Highest Value" />
              <QuestionBadge onClick={() => setQuestion("show all data")} label="Sample rows" />
            </div>
          </div>

          {/* Message Input bar */}
          <form onSubmit={handleAskAI} style={{
            display: 'flex',
            gap: 10,
            borderTop: '1px solid var(--border-color)',
            paddingTop: 12
          }}>
            <input
              type="text"
              placeholder="Ask a question about this dataset..."
              value={question}
              onChange={e => setQuestion(e.target.value)}
              className="input-field"
              style={{ flexGrow: 1, background: 'rgba(0,0,0,0.2)', fontSize: 13, height: 38 }}
            />
            <button
              type="submit"
              disabled={chatLoading || !question.trim()}
              className="btn btn-primary"
              style={{ width: 38, height: 38, padding: 0 }}
            >
              <Send size={16} />
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}

function TabButton({ active, onClick, label, icon }) {
  return (
    <button
      onClick={onClick}
      style={{
        display: 'flex',
        alignItems: 'center',
        gap: 8,
        padding: '6px 12px',
        background: active ? 'rgba(255,255,255,0.03)' : 'transparent',
        border: 'none',
        borderBottom: active ? '2px solid var(--primary)' : '2px solid transparent',
        color: active ? 'var(--text-primary)' : 'var(--text-muted)',
        fontWeight: active ? 600 : 500,
        fontSize: 13,
        cursor: 'pointer',
        transition: 'var(--transition-smooth)'
      }}
    >
      {icon}
      <span>{label}</span>
    </button>
  );
}

function QuestionBadge({ onClick, label }) {
  return (
    <button
      onClick={onClick}
      style={{
        fontSize: 10,
        fontWeight: 600,
        color: 'var(--text-secondary)',
        background: 'rgba(255,255,255,0.02)',
        border: '1px solid var(--border-color)',
        padding: '4px 10px',
        borderRadius: 20,
        cursor: 'pointer',
        transition: 'var(--transition-smooth)'
      }}
      onMouseOver={e => e.currentTarget.style.borderColor = 'var(--primary)'}
      onMouseOut={e => e.currentTarget.style.borderColor = 'var(--border-color)'}
    >
      {label}
    </button>
  );
}
