import React, { useEffect, useState } from 'react';
import { Settings, ShieldCheck, ToggleLeft, ToggleRight, Radio, Server, ShieldAlert } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

export default function AdminDashboard() {
  const { getHeaders, api_url } = useAuth();
  const [sources, setSources] = useState([]);
  const [loading, setLoading] = useState(true);

  const fetchSources = async () => {
    try {
      const res = await fetch(`${api_url}/api/ingestion/sources`, {
        headers: getHeaders()
      });
      if (res.ok) {
        setSources(await res.json());
      }
    } catch (err) {
      console.error("Failed to fetch sources list:", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchSources();
  }, []);

  const handleToggle = async (sourceId) => {
    try {
      const res = await fetch(`${api_url}/api/ingestion/sources/${sourceId}/toggle`, {
        method: 'POST',
        headers: getHeaders()
      });
      if (res.ok) {
        const data = await res.json();
        setSources(prev => prev.map(s => s.id === sourceId ? { ...s, enabled: data.enabled } : s));
      } else {
        const err = await res.json();
        alert(`Failed to toggle: ${err.detail}`);
      }
    } catch (err) {
      alert("API request failed.");
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
      <div className="page-header">
        <div>
          <h2 className="page-title">Admin Dashboard</h2>
          <p className="page-subtitle">Configure core platform options and control active public database integrations.</p>
        </div>
      </div>

      <div style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))',
        gap: 24
      }}>
        {/* Registry Manager */}
        <div className="glass-card" style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <Server size={20} color="var(--primary)" />
            <h3 style={{ fontSize: 16, fontWeight: 700 }}>Data Registries Registry</h3>
          </div>

          {loading ? (
            <div className="spinner" />
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
              {sources.map(src => (
                <div key={src.id} style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  background: 'rgba(255,255,255,0.01)',
                  border: '1px solid var(--border-color)',
                  padding: '12px 16px',
                  borderRadius: 'var(--radius-md)'
                }}>
                  <div>
                    <h4 style={{ fontWeight: 700, fontSize: 13 }}>{src.name}</h4>
                    <p style={{ fontSize: 10, color: 'var(--text-muted)', marginTop: 2 }}>{src.source_type}</p>
                  </div>

                  <button
                    onClick={() => handleToggle(src.id)}
                    style={{
                      background: 'transparent',
                      border: 'none',
                      cursor: 'pointer',
                      color: src.enabled ? 'var(--success)' : 'var(--text-muted)',
                      display: 'flex'
                    }}
                  >
                    {src.enabled ? <ToggleRight size={32} /> : <ToggleLeft size={32} style={{ color: 'var(--text-muted)' }} />}
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* System parameters */}
        <div className="glass-card" style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <ShieldCheck size={20} color="var(--secondary)" />
            <h3 style={{ fontSize: 16, fontWeight: 700 }}>System Health & Security</h3>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 12, fontSize: 13 }}>
            <AdminParamRow label="PostgreSQL Status" value="Online" color="var(--success)" />
            <AdminParamRow label="File Storage Provider" value="Supabase (Local Fallback Ready)" color="var(--info)" />
            <AdminParamRow label="AI Query Sandbox Engine" value="Strict SELECT-Only Filter" color="var(--primary)" />
            <AdminParamRow label="Max Upload Size Limit" value="100 Megabytes" color="var(--text-primary)" />
            <AdminParamRow label="Audit Logging" value="Active (Standard Enforced)" color="var(--success)" />
          </div>
        </div>
      </div>
    </div>
  );
}

function AdminParamRow({ label, value, color }) {
  return (
    <div style={{
      display: 'flex',
      justifyContent: 'space-between',
      borderBottom: '1px solid var(--border-color)',
      paddingBottom: 8
    }}>
      <span style={{ color: 'var(--text-secondary)' }}>{label}</span>
      <span style={{ fontWeight: 600, color: color }}>{value}</span>
    </div>
  );
}
