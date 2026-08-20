import React, { useEffect, useState } from 'react';
import { Search, SlidersHorizontal, Eye, X } from 'lucide-react';
import { api } from '../api';
import type { AuditRecord } from '../api';

interface AuditLogsProps {
  refreshTrigger: number;
}

export const AuditLogs: React.FC<AuditLogsProps> = ({ refreshTrigger }) => {
  const [logs, setLogs] = useState<AuditRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  
  // Filters state
  const [autonomyFilter, setAutonomyFilter] = useState<string>('');
  const [riskFilter, setRiskFilter] = useState<string>('');
  const [searchQuery, setSearchQuery] = useState<string>('');

  // Selected log for detailed view
  const [selectedLog, setSelectedLog] = useState<AuditRecord | null>(null);
  const [timeline, setTimeline] = useState<AuditRecord[]>([]);
  const [timelineLoading, setTimelineLoading] = useState(false);

  const fetchLogs = async () => {
    setLoading(true);
    setError(null);
    try {
      // Fetch all logs
      const data = await api.getAuditLogs({
        autonomy_level: autonomyFilter || undefined,
        risk_level: riskFilter || undefined,
      });
      // Sort logs descending by timestamp
      data.sort((a, b) => new Date(b.timestamp).getTime() - new Date(a.timestamp).getTime());
      setLogs(data);
    } catch (err: any) {
      console.error(err);
      setError('Failed to fetch audit logs.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchLogs();
  }, [autonomyFilter, riskFilter, refreshTrigger]);

  const loadTimeline = async (actionId: string) => {
    setTimelineLoading(true);
    try {
      const relatedLogs = await api.getAuditLogs({ action_id: actionId });
      // Sort chronological ascending
      relatedLogs.sort((a, b) => new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime());
      setTimeline(relatedLogs);
    } catch (err) {
      console.error('Failed to load action timeline', err);
      setTimeline([]);
    } finally {
      setTimelineLoading(false);
    }
  };

  const handleRowClick = async (log: AuditRecord) => {
    setSelectedLog(log);
    loadTimeline(log.action_id);
  };

  const getRiskColor = (level: string) => {
    switch (level) {
      case 'LOW': return 'risk-low';
      case 'MEDIUM': return 'risk-medium';
      case 'HIGH': return 'risk-high';
      default: return '';
    }
  };

  const getAutonomyColor = (level: string) => {
    switch (level) {
      case 'AUTONOMOUS': return 'auto-autonomous';
      case 'CONFIRM': return 'auto-confirm';
      case 'FULL_REVIEW': return 'auto-review';
      default: return '';
    }
  };

  const formatTime = (isoString: string) => {
    const d = new Date(isoString);
    return d.toLocaleString();
  };

  // Filter logs locally based on search query
  const filteredLogs = logs.filter(log => {
    const q = searchQuery.toLowerCase();
    return (
      log.action_type.toLowerCase().includes(q) ||
      log.target.toLowerCase().includes(q) ||
      log.event_type.toLowerCase().includes(q) ||
      log.workflow_status.toLowerCase().includes(q)
    );
  });

  return (
    <div className="tab-pane">
      <div className="section-header">
        <h1>Audit Trail</h1>
        <p>Analyze the complete historic record of database actions, risk routing choices, and execution audits.</p>
      </div>

      {error && (
        <div className="alert alert-error">
          <div className="alert-body">
            <p>{error}</p>
          </div>
        </div>
      )}

      {/* Filter and Search Bar */}
      <div className="filters-card card flex-row flex-between flex-wrap gap-4">
        <div className="search-box">
          <Search className="search-icon" size={16} />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search by action, target or status..."
          />
        </div>

        <div className="filter-controls flex-row gap-3">
          <div className="filter-select">
            <SlidersHorizontal size={14} className="filter-icon" />
            <select
              value={autonomyFilter}
              onChange={(e) => setAutonomyFilter(e.target.value)}
            >
              <option value="">All Autonomy Decisions</option>
              <option value="AUTONOMOUS">Autonomous</option>
              <option value="CONFIRM">Confirm</option>
              <option value="FULL_REVIEW">Full Review</option>
            </select>
          </div>

          <div className="filter-select">
            <SlidersHorizontal size={14} className="filter-icon" />
            <select
              value={riskFilter}
              onChange={(e) => setRiskFilter(e.target.value)}
            >
              <option value="">All Risk Levels</option>
              <option value="LOW">Low</option>
              <option value="MEDIUM">Medium</option>
              <option value="HIGH">High</option>
            </select>
          </div>
        </div>
      </div>

      {/* Audit Logs Table */}
      <div className="audit-table-card card mt-4 overflow-x">
        {loading ? (
          <div className="loading-state">
            <span className="spinner"></span> Loading logs...
          </div>
        ) : filteredLogs.length === 0 ? (
          <div className="empty-state">
            <h3>No Audit Logs Found</h3>
            <p>Try modifying your filters or search query.</p>
          </div>
        ) : (
          <table className="audit-table">
            <thead>
              <tr>
                <th>Time</th>
                <th>Event Type</th>
                <th>Action</th>
                <th>Target</th>
                <th>Risk Score</th>
                <th>Risk Level</th>
                <th>Autonomy</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {filteredLogs.map((log) => (
                <tr
                  key={log.id}
                  onClick={() => handleRowClick(log)}
                  className="interactive-row"
                >
                  <td className="font-mono text-sm nowrap">{formatTime(log.timestamp)}</td>
                  <td>
                    <span className="event-badge font-mono">{log.event_type}</span>
                  </td>
                  <td>
                    <span className="badge badge-secondary font-mono">{log.action_type}</span>
                  </td>
                  <td className="font-mono font-bold">{log.target}</td>
                  <td className="font-mono text-center">{log.risk_score.toFixed(1)}</td>
                  <td>
                    <span className={`badge ${getRiskColor(log.risk_level)}`}>
                      {log.risk_level}
                    </span>
                  </td>
                  <td>
                    <span className={`badge ${getAutonomyColor(log.autonomy_level)}`}>
                      {log.autonomy_level.replace('_', ' ')}
                    </span>
                  </td>
                  <td>
                    <span className="font-bold uppercase text-xs">{log.workflow_status}</span>
                  </td>
                  <td className="text-center">
                    <button
                      className="btn btn-sm btn-icon"
                      onClick={(e) => {
                        e.stopPropagation();
                        handleRowClick(log);
                      }}
                    >
                      <Eye size={14} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Details Side Drawer */}
      {selectedLog && (
        <div className="drawer-overlay" onClick={() => setSelectedLog(null)}>
          <div className="drawer-content" onClick={(e) => e.stopPropagation()}>
            <div className="drawer-header">
              <div>
                <h2>Audit Log Entry</h2>
                <span className="text-xs text-muted font-mono">{selectedLog.id}</span>
              </div>
              <button className="btn btn-icon btn-close" onClick={() => setSelectedLog(null)}>
                <X size={20} />
              </button>
            </div>

            <div className="drawer-body">
              {/* Event Card */}
              <div className="drawer-section">
                <div className="detail-badge-row flex-wrap gap-2 mb-3">
                  <span className="badge badge-info">{selectedLog.event_type}</span>
                  <span className={`badge ${getRiskColor(selectedLog.risk_level)}`}>{selectedLog.risk_level} Risk</span>
                  <span className={`badge ${getAutonomyColor(selectedLog.autonomy_level)}`}>{selectedLog.autonomy_level.replace('_', ' ')}</span>
                </div>
                
                <div className="drawer-grid">
                  <div className="grid-item">
                    <div className="grid-label">Timestamp</div>
                    <div className="grid-value font-mono text-sm">{formatTime(selectedLog.timestamp)}</div>
                  </div>
                  <div className="grid-item">
                    <div className="grid-label">Action Target</div>
                    <div className="grid-value font-mono font-bold">{selectedLog.target}</div>
                  </div>
                  <div className="grid-item">
                    <div className="grid-label">Action Type</div>
                    <div className="grid-value font-mono font-bold badge badge-secondary">{selectedLog.action_type}</div>
                  </div>
                  <div className="grid-item">
                    <div className="grid-label">Workflow Status</div>
                    <div className="grid-value font-bold uppercase">{selectedLog.workflow_status}</div>
                  </div>
                </div>
              </div>

              {/* Risk Score Breakdown */}
              <div className="drawer-section">
                <h3>Risk Breakdown</h3>
                <div className="risk-metric-box mt-2 flex-row flex-between">
                  <div>
                    <span className="text-xs text-muted">Final Risk Score</span>
                    <h2 className="risk-score-large font-mono">{selectedLog.risk_score.toFixed(1)} <span className="text-base text-muted font-normal">/10.0</span></h2>
                  </div>
                  <div className="text-right">
                    <span className="text-xs text-muted">Autonomy Escalation</span>
                    <p className={`font-bold mt-1 ${selectedLog.confidence_escalated ? 'text-danger' : 'text-success'}`}>
                      {selectedLog.confidence_escalated ? 'Escalated (Low Confidence)' : 'Standard Routing'}
                    </p>
                  </div>
                </div>

                {/* Dimensions */}
                <div className="dimensions-table-wrapper mt-3">
                  <table className="dimensions-table font-mono text-sm">
                    <thead>
                      <tr>
                        <th>Dimension</th>
                        <th>Score</th>
                        <th>Weight</th>
                        <th>Contribution</th>
                      </tr>
                    </thead>
                    <tbody>
                      {selectedLog.risk_breakdown && Object.entries(selectedLog.risk_breakdown).map(([dim, details]: [string, any]) => {
                        // skip meta attributes inside risk_breakdown
                        if (['base_risk', 'final_risk', 'confidence', 'confidence_escalated', 'autonomy_level', 'risk_level'].includes(dim)) return null;
                        return (
                          <tr key={dim}>
                            <td className="capitalize font-sans">{dim.replace('_', ' ')}</td>
                            <td>{details.score?.toFixed(1) || '0.0'}</td>
                            <td>{((details.weight || 0) * 100).toFixed(0)}%</td>
                            <td>+{details.contribution?.toFixed(2) || '0.00'}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Resolved Properties */}
              <div className="drawer-section">
                <h3>Resolved Properties</h3>
                {selectedLog.resolved_properties ? (
                  <div className="resolved-grid mt-2">
                    <div className="resolved-item">
                      <span className="resolved-label">Original Record Count</span>
                      <span className="resolved-value font-mono">
                        {selectedLog.resolved_properties.original_record_count !== null 
                          ? selectedLog.resolved_properties.original_record_count 
                          : 'N/A'}
                      </span>
                    </div>
                    <div className="resolved-item">
                      <span className="resolved-label">Resolved Record Count</span>
                      <span className="resolved-value font-mono font-bold">
                        {selectedLog.resolved_properties.resolved_record_count !== null 
                          ? selectedLog.resolved_properties.resolved_record_count 
                          : 'N/A'}
                      </span>
                    </div>
                    <div className="resolved-item">
                      <span className="resolved-label">Original Regulatory Category</span>
                      <span className="resolved-value font-mono">
                        {selectedLog.resolved_properties.original_regulatory_category || 'N/A'}
                      </span>
                    </div>
                    <div className="resolved-item">
                      <span className="resolved-label">Resolved Regulatory Category</span>
                      <span className="resolved-value font-mono font-bold">
                        {selectedLog.resolved_properties.resolved_regulatory_category || 'N/A'}
                      </span>
                    </div>
                    <div className="resolved-item-full">
                      <span className="resolved-label">Resolution Source / Database Check</span>
                      <span className="resolved-value font-mono italic">
                        {selectedLog.resolved_properties.resolution_source}
                      </span>
                    </div>
                  </div>
                ) : (
                  <p className="text-muted text-sm italic">No resolved database properties for this action.</p>
                )}
              </div>

              {/* Explanations */}
              <div className="drawer-section">
                <h3>Governance Audit Explanation</h3>
                <ul className="explanation-list text-sm">
                  {selectedLog.explanation.map((exp, i) => (
                    <li key={i}>{exp}</li>
                  ))}
                </ul>
              </div>

              {/* Timeline */}
              <div className="drawer-section">
                <h3>Workflow History Timeline</h3>
                {timelineLoading ? (
                  <div className="timeline-loading text-center p-3 text-muted text-xs">
                    <span className="spinner spinner-xs"></span> Loading action history...
                  </div>
                ) : (
                  <div className="timeline mt-3">
                    {timeline.map((t, idx) => (
                      <div key={t.id} className="timeline-item">
                        <div className="timeline-node">
                          <span className={`node-dot ${t.id === selectedLog.id ? 'node-active' : ''}`}></span>
                          {idx < timeline.length - 1 && <span className="node-line"></span>}
                        </div>
                        <div className="timeline-content">
                          <div className="timeline-time font-mono">{formatTime(t.timestamp)}</div>
                          <div className="timeline-title font-mono font-bold text-xs">{t.event_type}</div>
                          <div className="timeline-desc text-xs text-muted">
                            Workflow status set to <strong>{t.workflow_status}</strong> (Risk: {t.risk_score.toFixed(1)})
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
