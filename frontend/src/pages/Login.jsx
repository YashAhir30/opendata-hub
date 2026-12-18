import React, { useState } from 'react';
import { useNavigate, Link } from 'react-router-dom';
import { KeyRound, Mail, Layers, ShieldCheck } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

export default function Login() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      await login(email, password);
      navigate('/');
    } catch (err) {
      setError(err.message || 'Incorrect credentials');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div style={{
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      minHeight: '100vh',
      width: '100vw',
      background: 'radial-gradient(circle at 50% 50%, #15102a 0%, var(--bg-main) 70%)',
      padding: 20
    }}>
      <div className="glass-card" style={{
        width: '100%',
        maxWidth: 400,
        padding: '40px 32px',
        display: 'flex',
        flexDirection: 'column',
        gap: 24,
        boxShadow: '0 20px 50px rgba(0,0,0,0.5)',
        border: '1px solid rgba(255,255,255,0.05)'
      }}>
        {/* Brand */}
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 12 }}>
          <div style={{
            background: 'linear-gradient(135deg, var(--primary) 0%, var(--accent-purple) 100%)',
            padding: 12,
            borderRadius: 'var(--radius-md)',
            color: 'white',
            display: 'flex',
            boxShadow: '0 4px 20px rgba(124,77,255,0.4)'
          }}>
            <Layers size={28} />
          </div>
          <div style={{ textAlign: 'center' }}>
            <h2 style={{ fontSize: 22, fontWeight: 800 }}>Welcome Back</h2>
            <p style={{ color: 'var(--text-secondary)', fontSize: 13, marginTop: 4 }}>Sign in to access your analytics workspace</p>
          </div>
        </div>

        {/* Demo Credentials Alert */}
        <div style={{
          background: 'rgba(0, 176, 255, 0.08)',
          border: '1px solid rgba(0, 176, 255, 0.2)',
          padding: 12,
          borderRadius: 'var(--radius-md)',
          display: 'flex',
          gap: 10,
          color: 'var(--info)',
          fontSize: 12,
          lineHeight: 1.4
        }}>
          <ShieldCheck size={20} style={{ flexShrink: 0 }} />
          <div>
            <strong>Demo Administrator Access:</strong><br />
            Email: <code>admin@opendatahub.ai</code><br />
            Password: <code>admin123</code>
          </div>
        </div>

        {error && (
          <div style={{
            background: 'rgba(255, 23, 68, 0.1)',
            border: '1px solid var(--danger)',
            color: '#ff4d6d',
            padding: 12,
            borderRadius: 'var(--radius-md)',
            fontSize: 13,
            fontWeight: 500
          }}>
            {error}
          </div>
        )}

        {/* Form */}
        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div className="form-group">
            <label className="form-label">Email Address</label>
            <div style={{ position: 'relative' }}>
              <Mail size={16} style={{ position: 'absolute', top: 14, left: 14, color: 'var(--text-muted)' }} />
              <input
                type="email"
                required
                placeholder="you@example.com"
                value={email}
                onChange={e => setEmail(e.target.value)}
                className="input-field"
                style={{ width: '100%', paddingLeft: 42 }}
              />
            </div>
          </div>

          <div className="form-group">
            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <label className="form-label">Password</label>
            </div>
            <div style={{ position: 'relative' }}>
              <KeyRound size={16} style={{ position: 'absolute', top: 14, left: 14, color: 'var(--text-muted)' }} />
              <input
                type="password"
                required
                placeholder="••••••••"
                value={password}
                onChange={e => setPassword(e.target.value)}
                className="input-field"
                style={{ width: '100%', paddingLeft: 42 }}
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={loading}
            className="btn btn-primary"
            style={{ width: '100%', height: 44, marginTop: 8 }}
          >
            {loading ? <div className="spinner" /> : <span>Sign In</span>}
          </button>
        </form>

        <p style={{ textAlign: 'center', fontSize: 13, color: 'var(--text-secondary)' }}>
          Don't have an account?{' '}
          <Link to="/register" style={{ color: 'var(--secondary)', textDecoration: 'none', fontWeight: 600 }}>
            Create Account
          </Link>
        </p>
      </div>
    </div>
  );
}
