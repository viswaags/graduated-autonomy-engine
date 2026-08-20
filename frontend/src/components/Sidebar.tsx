import React, { useEffect, useState } from 'react';
import { Terminal, ShieldCheck, FileText, AlertTriangle } from 'lucide-react';
import { api } from '../api';
import type { HealthStatus } from '../api';

interface SidebarProps {
  activeTab: 'console' | 'queue' | 'logs';
  setActiveTab: (tab: 'console' | 'queue' | 'logs') => void;
  pendingReviewCount: number;
}

export const Sidebar: React.FC<SidebarProps> = ({
  activeTab,
  setActiveTab,
  pendingReviewCount,
}) => {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [connected, setConnected] = useState<boolean>(false);

  const checkHealth = async () => {
    try {
      const data = await api.getHealth();
      setHealth(data);
      setConnected(data.status === 'healthy');
    } catch (err) {
      setHealth(null);
      setConnected(false);
    }
  };

  useEffect(() => {
    checkHealth();
    const interval = setInterval(checkHealth, 10000);
    return () => clearInterval(interval);
  }, []);

  return (
    <aside className="sidebar">
      <div className="sidebar-header">
        <div className="brand">
          <ShieldCheck className="brand-icon" />
          <div className="brand-text">
            <h2>G.A.E.</h2>
            <span>Autonomy Engine</span>
          </div>
        </div>
      </div>

      <nav className="sidebar-nav">
        <button
          onClick={() => setActiveTab('console')}
          className={`nav-item ${activeTab === 'console' ? 'active' : ''}`}
        >
          <Terminal className="nav-icon" />
          <span>Agent Console</span>
        </button>

        <button
          onClick={() => setActiveTab('queue')}
          className={`nav-item ${activeTab === 'queue' ? 'active' : ''}`}
        >
          <AlertTriangle className="nav-icon" />
          <span>Review Queue</span>
          {pendingReviewCount > 0 && (
            <span className="badge badge-warning">{pendingReviewCount}</span>
          )}
        </button>

        <button
          onClick={() => setActiveTab('logs')}
          className={`nav-item ${activeTab === 'logs' ? 'active' : ''}`}
        >
          <FileText className="nav-icon" />
          <span>Audit Logs</span>
        </button>
      </nav>

      <div className="sidebar-footer">
        <div className="connection-status">
          <div className="status-label">Backend Connection</div>
          <div className="status-value">
            <span className={`status-dot ${connected ? 'connected' : 'disconnected'}`}></span>
            <span>{connected ? 'Connected' : 'Disconnected'}</span>
          </div>
          {health && connected && (
            <div className="db-status">
              Database: {health.database}
            </div>
          )}
        </div>
      </div>
    </aside>
  );
};
