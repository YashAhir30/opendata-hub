import { useState, useEffect } from 'react';
import { Settings as SettingsIcon, Key, Check, X, AlertTriangle, ExternalLink, Shield, RefreshCw } from 'lucide-react';

const api_url = 'http://localhost:8000';

const getHeaders = () => {
  const token = localStorage.getItem('token');
  return token ? { Authorization: `Bearer ${token}` } : {};
};

// Live status light for a data source API.
// green = API genuinely reachable, red = not working, amber = key rejected,
// grey = no key connected yet, pulsing = still checking.
const STATUS_META = {
  up:         { color: '#00e676', label: 'Working' },
  down:       { color: '#ff1744', label: 'Not reachable' },
  auth_error: { color: '#ffab00', label: 'Key rejected' },
  no_key:     { color: '#8a8f98', label: 'No key' },
  checking:   { color: '#00b0ff', label: 'Checking…' },
};

function StatusLight({ status, latency }) {
  const meta = STATUS_META[status] || STATUS_META.checking;
  const pulsing = status === 'checking' || !status;
  return (
    <span title={latency != null ? `${meta.label} · ${latency}ms` : meta.label}
      style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 11, fontWeight: 700, color: meta.color }}>
      <span style={{
        width: 9, height: 9, borderRadius: '50%', background: meta.color,
        boxShadow: `0 0 8px ${meta.color}`, animation: pulsing ? 'pulse 1s infinite' : 'none'
      }} />
      {meta.label}
    </span>
  );
}

// Source configuration with registration URLs
const SOURCE_CONFIG = [
  { type: 'KAGGLE', name: 'Kaggle', icon: '📊', color: '#20BEFF', requiresKey: true, registrationUrl: 'https://www.kaggle.com/settings', keyFormat: 'username:key', description: 'Go to Kaggle → Settings → API → Create New Token. Enter as username:key' },
  { type: 'DATA_GOV_IN', name: 'Data.gov.in', icon: '🇮🇳', color: '#FF9933', requiresKey: true, registrationUrl: 'https://data.gov.in/user/register', keyFormat: 'API Key', description: 'Register at data.gov.in and copy your API key from your profile.' },
  { type: 'NASA', name: 'NASA', icon: '🚀', color: '#FC3D21', requiresKey: true, registrationUrl: 'https://api.nasa.gov/#signUp', keyFormat: 'API Key', description: 'Free registration at api.nasa.gov. DEMO_KEY available for testing.' },
  { type: 'NOAA', name: 'NOAA Climate', icon: '🌤️', color: '#0085CA', requiresKey: true, registrationUrl: 'https://www.ncdc.noaa.gov/cdo-web/token', keyFormat: 'Token', description: 'Request a free token from NOAA Climate Data Online.' },
  { type: 'HUGGING_FACE', name: 'Hugging Face', icon: '🤗', color: '#FFD21E', requiresKey: false, registrationUrl: 'https://huggingface.co/settings/tokens', keyFormat: 'Token (optional)', description: 'Optional. Public datasets work without a key. Add token for private datasets.' },
];

// Free sources that don't need API keys
const FREE_SOURCES = [
  { name: 'World Bank', icon: '🏦', color: '#009FDA', status: 'Connected', description: 'Free — no API key required' },
  { name: 'WHO', icon: '🏥', color: '#009ADE', status: 'Connected', description: 'Free — no API key required' },
  { name: 'Data.gov (US)', icon: '🇺🇸', color: '#112E51', status: 'Connected', description: 'Free — no API key required' },
  { name: 'Wikipedia', icon: '📚', color: '#636466', status: 'Connected', description: 'Free — no API key required' },
  { name: 'UCI ML Repository', icon: '🧪', color: '#1B3A5C', status: 'Connected', description: 'Free — no API key required' },
];

export default function Settings() {
  const [savedKeys, setSavedKeys] = useState([]);
  const [editingSource, setEditingSource] = useState(null);
  const [inputKey, setInputKey] = useState('');
  const [saving, setSaving] = useState(false);
  const [notification, setNotification] = useState(null);
  const [health, setHealth] = useState({});      // source_type -> {status, latency_ms}
  const [checking, setChecking] = useState(false);

  useEffect(() => {
    fetchSavedKeys();
    fetchHealth();
  }, []);

  const fetchHealth = async () => {
    setChecking(true);
    try {
      const res = await fetch(`${api_url}/api/ingestion/health`, { headers: getHeaders() });
      if (res.ok) {
        const data = await res.json();
        const map = {};
        (data.sources || []).forEach(s => { map[s.source_type] = s; });
        setHealth(map);
      }
    } catch (err) {
      console.error('Failed to fetch source health:', err);
    } finally {
      setChecking(false);
    }
  };

  // Map a display name / key-source to its health source_type
  const NAME_TO_TYPE = {
    'World Bank': 'WORLD_BANK', 'WHO': 'WHO', 'Data.gov (US)': 'DATA_GOV',
    'Wikipedia': 'WIKIMEDIA', 'UCI ML Repository': 'UCI_ML',
  };
  const statusFor = (key) => {
    const type = NAME_TO_TYPE[key] || key;
    const h = health[type];
    return { status: checking && !h ? 'checking' : (h ? h.status : 'checking'), latency: h ? h.latency_ms : null };
  };

  const fetchSavedKeys = async () => {
    try {
      const res = await fetch(`${api_url}/api/settings/api-keys`, {
        headers: getHeaders()
      });
      if (res.ok) {
        const data = await res.json();
        setSavedKeys(data);
      }
    } catch (err) {
      console.error('Failed to fetch API keys:', err);
    }
  };

  const handleSaveKey = async (sourceType) => {
    if (!inputKey.trim()) return;
    setSaving(true);
    try {
      const res = await fetch(`${api_url}/api/settings/api-keys`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...getHeaders()
        },
        body: JSON.stringify({
          source_type: sourceType,
          api_key: inputKey.trim(),
          label: sourceType
        })
      });
      if (res.ok) {
        setNotification({ type: 'success', message: `API key for ${sourceType} saved successfully!` });
        setEditingSource(null);
        setInputKey('');
        fetchSavedKeys();
      } else {
        const err = await res.json();
        setNotification({ type: 'error', message: err.detail || 'Failed to save key.' });
      }
    } catch (err) {
      setNotification({ type: 'error', message: 'Network error.' });
    } finally {
      setSaving(false);
      setTimeout(() => setNotification(null), 4000);
    }
  };

  const handleDeleteKey = async (sourceType) => {
    try {
      const res = await fetch(`${api_url}/api/settings/api-keys/${sourceType}`, {
        method: 'DELETE',
        headers: getHeaders()
      });
      if (res.ok) {
        setNotification({ type: 'success', message: `API key for ${sourceType} removed.` });
        fetchSavedKeys();
      }
    } catch (err) {
      setNotification({ type: 'error', message: 'Failed to remove key.' });
    }
    setTimeout(() => setNotification(null), 4000);
  };

  const isConnected = (sourceType) => savedKeys.some(k => k.source_type === sourceType);
  const getMaskedKey = (sourceType) => {
    const key = savedKeys.find(k => k.source_type === sourceType);
    return key ? key.masked_key : null;
  };

  return (
    <div style={{ padding: '32px 40px', maxWidth: 900 }}>
      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 16, marginBottom: 32 }}>
        <div style={{
          width: 48, height: 48, borderRadius: 'var(--radius-md)',
          background: 'linear-gradient(135deg, var(--primary), var(--secondary))',
          display: 'flex', alignItems: 'center', justifyContent: 'center'
        }}>
          <SettingsIcon size={24} color="white" />
        </div>
        <div style={{ flex: 1 }}>
          <h1 style={{ fontSize: 24, fontWeight: 800 }}>API Connections</h1>
          <p style={{ fontSize: 13, color: 'var(--text-secondary)' }}>
            Live status of every verified source. A green light means the API genuinely
            responded; red means it's unreachable right now.
          </p>
        </div>
        <button
          onClick={fetchHealth}
          disabled={checking}
          style={{
            display: 'flex', alignItems: 'center', gap: 6, fontSize: 12, fontWeight: 600,
            padding: '8px 14px', borderRadius: 8, cursor: checking ? 'default' : 'pointer',
            background: 'rgba(0,176,255,0.08)', border: '1px solid rgba(0,176,255,0.25)', color: '#00b0ff'
          }}
        >
          <RefreshCw size={14} style={{ animation: checking ? 'spin 1s linear infinite' : 'none' }} />
          {checking ? 'Checking…' : 'Re-check all'}
        </button>
      </div>
      <style>{`
        @keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: 0.35; } }
        @keyframes spin { to { transform: rotate(360deg); } }
      `}</style>

      {/* Notification */}
      {notification && (
        <div style={{
          padding: '12px 16px',
          borderRadius: 'var(--radius-md)',
          marginBottom: 24,
          background: notification.type === 'success' ? 'rgba(0, 230, 118, 0.1)' : 'rgba(255, 23, 68, 0.1)',
          border: `1px solid ${notification.type === 'success' ? 'rgba(0, 230, 118, 0.3)' : 'rgba(255, 23, 68, 0.3)'}`,
          color: notification.type === 'success' ? '#00e676' : '#ff1744',
          fontSize: 13, fontWeight: 600
        }}>
          {notification.type === 'success' ? <Check size={14} style={{ marginRight: 8 }} /> : <AlertTriangle size={14} style={{ marginRight: 8 }} />}
          {notification.message}
        </div>
      )}

      {/* Free Sources */}
      <div style={{ marginBottom: 32 }}>
        <h2 style={{ fontSize: 16, fontWeight: 700, marginBottom: 16, display: 'flex', alignItems: 'center', gap: 8 }}>
          <Shield size={18} color="#00e676" />
          Free Sources (No API Key Required)
        </h2>
        <div style={{ display: 'grid', gap: 12 }}>
          {FREE_SOURCES.map(source => (
            <div key={source.name} className="glass-card" style={{
              display: 'flex', alignItems: 'center', gap: 16, padding: '16px 20px',
              background: 'rgba(255,255,255,0.02)', border: '1px solid var(--border-color)', borderRadius: 'var(--radius-md)'
            }}>
              <span style={{ fontSize: 24 }}>{source.icon}</span>
              <div style={{ flex: 1 }}>
                <h3 style={{ fontSize: 14, fontWeight: 700 }}>{source.name}</h3>
                <p style={{ fontSize: 11, color: 'var(--text-secondary)' }}>{source.description}</p>
              </div>
              <StatusLight {...statusFor(source.name)} />
            </div>
          ))}
        </div>
      </div>

      {/* Key-Required Sources */}
      <div>
        <h2 style={{ fontSize: 16, fontWeight: 700, marginBottom: 16, display: 'flex', alignItems: 'center', gap: 8 }}>
          <Key size={18} color="#ffea00" />
          Sources Requiring API Key (Free Registration)
        </h2>
        <div style={{ display: 'grid', gap: 12 }}>
          {SOURCE_CONFIG.map(source => {
            const connected = isConnected(source.type);
            const masked = getMaskedKey(source.type);
            const isEditing = editingSource === source.type;

            return (
              <div key={source.type} className="glass-card" style={{
                display: 'flex', flexDirection: 'column', gap: 12, padding: '16px 20px',
                background: connected ? 'rgba(0, 230, 118, 0.03)' : 'rgba(255,255,255,0.02)',
                border: connected ? '1px solid rgba(0, 230, 118, 0.15)' : '1px solid var(--border-color)',
                borderRadius: 'var(--radius-md)'
              }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
                  <span style={{ fontSize: 24 }}>{source.icon}</span>
                  <div style={{ flex: 1 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                      <h3 style={{ fontSize: 14, fontWeight: 700 }}>{source.name}</h3>
                      <StatusLight {...statusFor(source.type)} />
                      {connected && (
                        <span style={{
                          fontSize: 10, fontWeight: 700, color: '#00e676',
                          background: 'rgba(0, 230, 118, 0.1)', padding: '2px 8px', borderRadius: 10
                        }}>Key saved</span>
                      )}
                    </div>
                    <p style={{ fontSize: 11, color: 'var(--text-secondary)' }}>{source.description}</p>
                    {connected && masked && (
                      <p style={{ fontSize: 11, color: 'var(--text-secondary)', fontFamily: 'monospace', marginTop: 4 }}>
                        Key: {masked}
                      </p>
                    )}
                  </div>
                  <div style={{ display: 'flex', gap: 8 }}>
                    <a
                      href={source.registrationUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      style={{
                        fontSize: 11, color: '#00b0ff', display: 'flex', alignItems: 'center', gap: 4,
                        textDecoration: 'none', padding: '6px 10px', borderRadius: 6,
                        background: 'rgba(0, 176, 255, 0.08)', border: '1px solid rgba(0, 176, 255, 0.2)'
                      }}
                    >
                      <ExternalLink size={12} /> Get Key
                    </a>
                    {connected ? (
                      <button
                        onClick={() => handleDeleteKey(source.type)}
                        style={{
                          fontSize: 11, color: '#ff1744', display: 'flex', alignItems: 'center', gap: 4,
                          padding: '6px 10px', borderRadius: 6, cursor: 'pointer',
                          background: 'rgba(255, 23, 68, 0.08)', border: '1px solid rgba(255, 23, 68, 0.2)'
                        }}
                      >
                        <X size={12} /> Remove
                      </button>
                    ) : (
                      <button
                        onClick={() => { setEditingSource(source.type); setInputKey(''); }}
                        className="btn btn-primary"
                        style={{ fontSize: 11, padding: '6px 14px', height: 30 }}
                      >
                        Connect
                      </button>
                    )}
                  </div>
                </div>

                {/* Inline key input */}
                {isEditing && (
                  <div style={{ display: 'flex', gap: 8, paddingTop: 8, borderTop: '1px solid rgba(255,255,255,0.06)' }}>
                    <input
                      type="password"
                      value={inputKey}
                      onChange={e => setInputKey(e.target.value)}
                      placeholder={`Enter your ${source.keyFormat}...`}
                      className="input-field"
                      style={{ flex: 1, padding: '8px 12px', fontSize: 12, background: 'rgba(0,0,0,0.3)' }}
                      onKeyDown={e => e.key === 'Enter' && handleSaveKey(source.type)}
                    />
                    <button
                      onClick={() => handleSaveKey(source.type)}
                      disabled={saving || !inputKey.trim()}
                      className="btn btn-primary"
                      style={{ fontSize: 11, padding: '8px 16px', height: 34 }}
                    >
                      {saving ? 'Saving...' : 'Save Key'}
                    </button>
                    <button
                      onClick={() => { setEditingSource(null); setInputKey(''); }}
                      style={{
                        fontSize: 11, padding: '8px 12px', height: 34, borderRadius: 6,
                        background: 'rgba(255,255,255,0.05)', border: '1px solid var(--border-color)',
                        color: 'var(--text-secondary)', cursor: 'pointer'
                      }}
                    >
                      Cancel
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* Info footer */}
      <div style={{
        marginTop: 32, padding: 16, borderRadius: 'var(--radius-md)',
        background: 'rgba(0, 176, 255, 0.05)', border: '1px solid rgba(0, 176, 255, 0.15)',
        fontSize: 12, color: 'var(--text-secondary)', lineHeight: 1.5
      }}>
        <strong style={{ color: '#00b0ff' }}>🔒 Security Note:</strong> Your API keys are encoded and stored securely in the database.
        They are never displayed in full after saving. Keys are only used server-side to authenticate
        requests to third-party data APIs on your behalf.
      </div>
    </div>
  );
}
