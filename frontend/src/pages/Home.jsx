import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Database,
  Layers,
  Sparkles,
  HelpCircle,
  ArrowRight,
  TrendingUp,
  Cpu,
  RefreshCw,
  Globe
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';

export default function Home() {
  const { getHeaders, api_url } = useAuth();
  const navigate = useNavigate();
  const [sources, setSources] = useState([]);
  const [datasets, setDatasets] = useState([]);
  const [loading, setLoading] = useState(true);
  const [ingesting, setIngesting] = useState(null); // ID of source currently ingesting
  const [successMsg, setSuccessMsg] = useState('');

  const fetchData = async () => {
    try {
      const [sourcesRes, datasetsRes] = await Promise.all([
        fetch(`${api_url}/api/ingestion/sources`, { headers: getHeaders() }),
        fetch(`${api_url}/api/datasets`, { headers: getHeaders() })
      ]);

      if (sourcesRes.ok) setSources(await sourcesRes.json());
      if (datasetsRes.ok) setDatasets(await datasetsRes.json());
    } catch (err) {
      console.error("Failed to load home page statistics:", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, []);

  const triggerIngest = async (sourceId, sourceName) => {
    setIngesting(sourceId);
    setSuccessMsg('');
    try {
      // Configure specific default payloads for WB, Kaggle, HF to make them immediately succeed
      let options = {};
      let datasetName = "";
      if (sourceName.toLowerCase().includes("world bank")) {
        datasetName = "Global Population Statistics";
        options = { indicator: "SP.POP.TOTL", indicator_name: "Total Population" };
      } else if (sourceName.toLowerCase().includes("kaggle")) {
        datasetName = "Sales Performance Analysis";
        options = {};
      } else {
        datasetName = "Iris Flower Classification";
        options = {};
      }

      const res = await fetch(`${api_url}/api/ingestion/trigger`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...getHeaders()
        },
        body: JSON.stringify({
          source_id: sourceId,
          dataset_name: datasetName,
          options: options
        })
      });

      if (res.ok) {
        setSuccessMsg(`Collection triggered for '${sourceName}'! Refreshed dataset explorer in 2s.`);
        setTimeout(() => {
          navigate('/datasets');
        }, 3000);
      } else {
        const err = await res.json();
        alert(`Ingestion failed: ${err.detail || 'API error'}`);
      }
    } catch (err) {
      alert(`Network error triggering collection: ${err.message}`);
    } finally {
      setIngesting(null);
    }
  };

  if (loading) {
    return (
      <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '50vh' }}>
        <div className="spinner" />
      </div>
    );
  }

  // Calculate statistics
  const totalDatasets = datasets.length;
  const publicDatasets = datasets.filter(d => d.visibility === 'PUBLIC').length;
  const successQuality = datasets.filter(d => d.status === 'SUCCESS').length;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
      {/* Welcome Hero Banner */}
      <div className="glass-card" style={{
        background: 'linear-gradient(135deg, rgba(30, 20, 70, 0.4) 0%, rgba(10, 11, 15, 0.9) 100%)',
        border: '1px solid rgba(124, 77, 255, 0.25)',
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        padding: '32px 40px',
        position: 'relative',
        overflow: 'hidden'
      }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12, maxWidth: '60%', zIndex: 2 }}>
          <div style={{
            background: 'rgba(124, 77, 255, 0.1)',
            border: '1px solid rgba(124, 77, 255, 0.3)',
            padding: '4px 10px',
            borderRadius: 50,
            fontSize: 11,
            fontWeight: 600,
            color: 'var(--primary)',
            alignSelf: 'flex-start',
            display: 'flex',
            alignItems: 'center',
            gap: 6
          }}>
            <Sparkles size={12} />
            <span>AI Analytics Ingest Active</span>
          </div>
          <h2 style={{ fontSize: 28, fontWeight: 800, lineHeight: 1.2 }}>
            Empower Your Datasets with AI Intelligence
          </h2>
          <p style={{ color: 'var(--text-secondary)', lineHeight: 1.5, fontSize: 13 }}>
            Upload CSV/XLSX workbooks or pull directly from approved open APIs.
            OpenData Hub automatically sanitizes types, generates summary analytics, builds dashboards, and executes conversational AI queries.
          </p>
          <div style={{ display: 'flex', gap: 12, marginTop: 12 }}>
            <button className="btn btn-primary" onClick={() => navigate('/upload')}>
              <span>Upload Dataset</span>
              <ArrowRight size={16} />
            </button>
            <button className="btn btn-secondary" onClick={() => navigate('/datasets')}>
              <span>Browse Public Data</span>
            </button>
          </div>
        </div>

        {/* Dynamic Abstract Visual in CSS */}
        <div style={{
          width: 200,
          height: 200,
          borderRadius: '50%',
          background: 'linear-gradient(135deg, var(--primary) 0%, var(--secondary) 100%)',
          filter: 'blur(80px)',
          opacity: 0.2,
          position: 'absolute',
          right: 40,
          top: -20,
          zIndex: 1
        }} />
        <div style={{
          border: '1px solid rgba(124, 77, 255, 0.1)',
          padding: 24,
          borderRadius: '50%',
          display: 'flex',
          color: 'var(--primary)',
          background: 'rgba(124, 77, 255, 0.03)',
          zIndex: 2,
          boxShadow: '0 0 40px rgba(124, 77, 255, 0.1)'
        }} className="pulse-glow">
          <Cpu size={72} />
        </div>
      </div>

      {successMsg && (
        <div style={{
          background: 'rgba(0, 230, 118, 0.1)',
          border: '1px solid var(--success)',
          color: 'var(--success)',
          padding: 16,
          borderRadius: 'var(--radius-md)',
          fontWeight: 500
        }}>
          {successMsg}
        </div>
      )}

      {/* KPI Cards Grid */}
      <div style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
        gap: 20
      }}>
        <KPICard
          title="Total Ingested Datasets"
          value={totalDatasets}
          icon={<Database size={20} color="var(--primary)" />}
          desc="Structured analytical datasets"
        />
        <KPICard
          title="Public Repositories"
          value={publicDatasets}
          icon={<Globe size={20} color="var(--secondary)" />}
          desc="Access enabled to guests"
        />
        <KPICard
          title="Analysis Workspaces"
          value={successQuality}
          icon={<TrendingUp size={20} color="var(--success)" />}
          desc="Processed successfully"
        />
      </div>

      {/* Public Registries Section */}
      <div className="glass-card" style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
        <div>
          <h3 style={{ fontSize: 18, fontWeight: 700 }}>Approved Public Data Ingestion</h3>
          <p style={{ color: 'var(--text-secondary)', fontSize: 13, marginTop: 4 }}>
            Import live metadata or structured series in one-click from official open repositories.
          </p>
        </div>

        <div style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
          gap: 20
        }}>
          {sources.map(src => (
            <div key={src.id} style={{
              background: 'rgba(255, 255, 255, 0.02)',
              border: '1px solid var(--border-color)',
              borderRadius: 'var(--radius-md)',
              padding: 20,
              display: 'flex',
              flexDirection: 'column',
              justifyContent: 'space-between',
              gap: 16,
              opacity: src.enabled ? 1 : 0.5,
              transition: 'var(--transition-smooth)'
            }}>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <h4 style={{ fontWeight: 700, fontSize: 15 }}>{src.name}</h4>
                  <span style={{
                    fontSize: 10,
                    fontWeight: 600,
                    padding: '2px 8px',
                    borderRadius: 20,
                    background: src.enabled ? 'rgba(0, 230, 118, 0.1)' : 'rgba(255, 23, 68, 0.1)',
                    color: src.enabled ? 'var(--success)' : 'var(--danger)'
                  }}>
                    {src.enabled ? 'Active' : 'Disabled'}
                  </span>
                </div>
                <p style={{ color: 'var(--text-secondary)', fontSize: 12, lineHeight: 1.4 }}>
                  {src.description}
                </p>
              </div>

              {src.enabled && (
                <button
                  disabled={ingesting !== null}
                  onClick={() => triggerIngest(src.id, src.name)}
                  className="btn btn-accent"
                  style={{ width: '100%', fontSize: 12, padding: '8px 12px' }}
                >
                  {ingesting === src.id ? (
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                      <RefreshCw size={12} className="spinner" />
                      <span>Retrieving API...</span>
                    </div>
                  ) : (
                    <span>Collect Dataset</span>
                  )}
                </button>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function KPICard({ title, value, icon, desc }) {
  return (
    <div className="glass-card" style={{
      display: 'flex',
      alignItems: 'center',
      gap: 20,
      background: 'rgba(255, 255, 255, 0.02)'
    }}>
      <div style={{
        background: 'rgba(255,255,255,0.03)',
        border: '1px solid var(--border-color)',
        padding: 12,
        borderRadius: 'var(--radius-md)'
      }}>
        {icon}
      </div>
      <div>
        <p style={{ color: 'var(--text-secondary)', fontSize: 12, fontWeight: 500 }}>{title}</p>
        <h4 style={{ fontSize: 24, fontWeight: 800, margin: '4px 0' }}>{value}</h4>
        <p style={{ color: 'var(--text-muted)', fontSize: 10 }}>{desc}</p>
      </div>
    </div>
  );
}
