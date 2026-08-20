import React, { useState } from 'react';
import { Play, AlertTriangle, XCircle, CheckCircle, Info, HelpCircle } from 'lucide-react';
import { api } from '../api';
import type { AgentRunResponse } from '../api';

interface AgentConsoleProps {
  onWorkflowStateChange: () => void;
}

export const AgentConsole: React.FC<AgentConsoleProps> = ({ onWorkflowStateChange }) => {
  const [message, setMessage] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [runResponse, setRunResponse] = useState<AgentRunResponse | null>(null);
  const [actionLoading, setActionLoading] = useState(false);
  const [actionMessage, setActionMessage] = useState<string | null>(null);

  const suggestions = [
    { label: 'Read User Department (Low Risk)', text: 'Read the department of user 101' },
    { label: 'Update Department to AI (Medium Risk)', text: 'Change user 101 department to AI' },
    { label: 'Delete Inactive Users (High Risk - Bulk)', text: 'Delete all inactive users' },
    { label: 'Update PII Table (High Risk - Regulatory)', text: 'Change user 101 department to AI on table demo_users' },
  ];

  const handleRunAgent = async (txt: string) => {
    if (!txt.trim()) return;
    setLoading(true);
    setError(null);
    setRunResponse(null);
    setActionMessage(null);
    try {
      const res = await api.runAgent(txt);
      setRunResponse(res);
      onWorkflowStateChange();
    } catch (err: any) {
      console.error(err);
      setError(err.response?.data?.detail || 'Failed to execute the agent. Make sure the API key is set and backend database is running.');
    } finally {
      setLoading(false);
    }
  };

  const handleConfirmAction = async (actionId: string) => {
    setActionLoading(true);
    setActionMessage(null);
    try {
      const res = await api.confirmAction(actionId);
      if (runResponse) {
        setRunResponse({
          ...runResponse,
          workflow: res,
        });
      }
      setActionMessage('Action confirmed and executed successfully.');
      onWorkflowStateChange();
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to confirm action.');
    } finally {
      setActionLoading(false);
    }
  };

  const handleRejectAction = async (actionId: string) => {
    setActionLoading(true);
    setActionMessage(null);
    try {
      const res = await api.rejectAction(actionId);
      if (runResponse) {
        setRunResponse({
          ...runResponse,
          workflow: res,
        });
      }
      setActionMessage('Action request rejected. Action was not executed.');
      onWorkflowStateChange();
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to reject action.');
    } finally {
      setActionLoading(false);
    }
  };

  const handleApproveReview = async (reviewId: string) => {
    setActionLoading(true);
    setActionMessage(null);
    try {
      const res = await api.approveReview(reviewId);
      if (runResponse) {
        setRunResponse({
          ...runResponse,
          workflow: res,
        });
      }
      setActionMessage('Review approved and action executed.');
      onWorkflowStateChange();
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to approve review.');
    } finally {
      setActionLoading(false);
    }
  };

  const handleRejectReview = async (reviewId: string) => {
    setActionLoading(true);
    setActionMessage(null);
    try {
      const res = await api.rejectReview(reviewId);
      if (runResponse) {
        setRunResponse({
          ...runResponse,
          workflow: res,
        });
      }
      setActionMessage('Review rejected. Action blocked.');
      onWorkflowStateChange();
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to reject review.');
    } finally {
      setActionLoading(false);
    }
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

  return (
    <div className="tab-pane">
      <div className="section-header">
        <h1>Agent Console</h1>
        <p>Propose actions to Gemini and route them through the Graduated Autonomy governance system.</p>
      </div>

      <div className="console-input-card card">
        <h3>Tell the agent what you want to do...</h3>
        <div className="input-group">
          <textarea
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            placeholder="e.g., Change user 101's department to AI"
            disabled={loading}
            rows={3}
          />
          <div className="input-actions">
            <button
              onClick={() => handleRunAgent(message)}
              className="btn btn-primary"
              disabled={loading || !message.trim()}
            >
              {loading ? (
                <>
                  <span className="spinner"></span> Running Agent...
                </>
              ) : (
                <>
                  <Play size={16} /> Run Agent
                </>
              )}
            </button>
          </div>
        </div>

        <div className="suggestions">
          <span className="suggestions-title">Suggestions:</span>
          <div className="suggestions-chips">
            {suggestions.map((s, idx) => (
              <button
                key={idx}
                className="chip"
                onClick={() => {
                  setMessage(s.text);
                  handleRunAgent(s.text);
                }}
                disabled={loading}
              >
                {s.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {error && (
        <div className="alert alert-error">
          <XCircle className="alert-icon" />
          <div className="alert-body">
            <h4>Execution Error</h4>
            <p>{error}</p>
          </div>
        </div>
      )}

      {runResponse && (
        <div className="results-grid">
          {/* Action Proposal Section */}
          <div className="card results-card flex-col">
            <div className="card-header">
              <h2>Action Proposal</h2>
              <span className="badge badge-secondary font-mono">Gemini Decoded</span>
            </div>
            
            <div className="proposal-details">
              <div className="detail-item">
                <span className="detail-label">Action Type</span>
                <span className="detail-value font-mono badge badge-info">{runResponse.proposed_action.action_type}</span>
              </div>
              <div className="detail-item">
                <span className="detail-label">Target Entity</span>
                <span className="detail-value font-mono font-bold">{runResponse.proposed_action.target}</span>
              </div>
              <div className="detail-item">
                <span className="detail-label">Description</span>
                <span className="detail-value italic text-muted">"{runResponse.proposed_action.description}"</span>
              </div>
              
              <div className="detail-item-block">
                <span className="detail-label">Parsed Parameters</span>
                <pre className="parameters-pre">
                  {JSON.stringify(runResponse.proposed_action.parameters, null, 2)}
                </pre>
              </div>
            </div>
          </div>

          {/* Governance & Risk Section */}
          <div className="card results-card flex-col">
            <div className="card-header">
              <h2>Risk &amp; Governance</h2>
              <span className="badge badge-secondary font-mono">Autonomy Assessed</span>
            </div>

            {/* Risk Assessment Card */}
            <div className={`risk-assessment-card ${getRiskColor(runResponse.workflow.risk_level)}`}>
              <div className="risk-metric">
                <span className="risk-score-value">{runResponse.workflow.risk_score.toFixed(1)}</span>
                <span className="risk-score-max">/10.0</span>
              </div>
              <div className="risk-badges">
                <div className="risk-badge-group">
                  <span className="badge-title">Risk Level</span>
                  <span className={`badge ${getRiskColor(runResponse.workflow.risk_level)}`}>
                    {runResponse.workflow.risk_level}
                  </span>
                </div>
                <div className="risk-badge-group">
                  <span className="badge-title">Autonomy Decision</span>
                  <span className={`badge ${getAutonomyColor(runResponse.workflow.autonomy_level)}`}>
                    {runResponse.workflow.autonomy_level.replace('_', ' ')}
                  </span>
                </div>
              </div>
            </div>

            {/* Four Risk Dimensions */}
            <div className="risk-dimensions">
              <h3>Risk Dimensions</h3>
              
              <div className="dimension-bar-item">
                <div className="dimension-bar-header">
                  <span>Reversibility</span>
                  <span className="font-mono">{runResponse.workflow.risk_assessment.dimension_scores.reversibility.toFixed(1)}/10</span>
                </div>
                <div className="progress-bg">
                  <div
                    className={`progress-fill ${getRiskColor(runResponse.workflow.risk_assessment.dimension_scores.reversibility < 3 ? 'LOW' : runResponse.workflow.risk_assessment.dimension_scores.reversibility < 7 ? 'MEDIUM' : 'HIGH')}`}
                    style={{ width: `${runResponse.workflow.risk_assessment.dimension_scores.reversibility * 10}%` }}
                  ></div>
                </div>
              </div>

              <div className="dimension-bar-item">
                <div className="dimension-bar-header">
                  <span>Data Scope</span>
                  <span className="font-mono">{runResponse.workflow.risk_assessment.dimension_scores.data_scope.toFixed(1)}/10</span>
                </div>
                <div className="progress-bg">
                  <div
                    className={`progress-fill ${getRiskColor(runResponse.workflow.risk_assessment.dimension_scores.data_scope < 3 ? 'LOW' : runResponse.workflow.risk_assessment.dimension_scores.data_scope < 7 ? 'MEDIUM' : 'HIGH')}`}
                    style={{ width: `${runResponse.workflow.risk_assessment.dimension_scores.data_scope * 10}%` }}
                  ></div>
                </div>
              </div>

              <div className="dimension-bar-item">
                <div className="dimension-bar-header">
                  <span>Regulatory</span>
                  <span className="font-mono">{runResponse.workflow.risk_assessment.dimension_scores.regulatory.toFixed(1)}/10</span>
                </div>
                <div className="progress-bg">
                  <div
                    className={`progress-fill ${getRiskColor(runResponse.workflow.risk_assessment.dimension_scores.regulatory < 3 ? 'LOW' : runResponse.workflow.risk_assessment.dimension_scores.regulatory < 7 ? 'MEDIUM' : 'HIGH')}`}
                    style={{ width: `${runResponse.workflow.risk_assessment.dimension_scores.regulatory * 10}%` }}
                  ></div>
                </div>
              </div>

              <div className="dimension-bar-item">
                <div className="dimension-bar-header flex-between">
                  <span>Gemini Confidence</span>
                  <span className="font-mono">
                    {runResponse.workflow.risk_assessment.confidence !== null 
                      ? `${(runResponse.workflow.risk_assessment.confidence * 100).toFixed(0)}%` 
                      : 'N/A'}
                  </span>
                </div>
                <div className="progress-bg">
                  <div
                    className={`progress-fill ${runResponse.workflow.risk_assessment.confidence_escalated ? 'risk-high' : 'risk-low'}`}
                    style={{ width: `${(runResponse.workflow.risk_assessment.confidence ?? 1) * 100}%` }}
                  ></div>
                </div>
                {runResponse.workflow.risk_assessment.confidence_escalated && (
                  <span className="escalation-alert">
                    ⚠ Escalled autonomy tier due to low confidence.
                  </span>
                )}
              </div>
            </div>

            <div className="risk-explanations">
              <h3>Governance Explanation</h3>
              <ul>
                {runResponse.workflow.risk_assessment.explanation.map((exp, i) => (
                  <li key={i}>{exp}</li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      )}

      {/* Workflow Action State UX */}
      {runResponse && (
        <div className="workflow-card card">
          <h3>Autonomy Action Panel</h3>
          
          {actionMessage && (
            <div className="alert alert-info">
              <Info className="alert-icon" />
              <div className="alert-body">
                <p>{actionMessage}</p>
              </div>
            </div>
          )}

          {/* AUTONOMOUS State */}
          {runResponse.workflow.autonomy_level === 'AUTONOMOUS' && (
            <div className="workflow-action-state state-autonomous">
              <div className="state-status-title">
                <CheckCircle className="status-icon" />
                <span>✓ Automatically Executed</span>
              </div>
              <p className="state-desc text-muted">
                This action falls below the autonomous risk threshold (2.5) and was executed automatically by the engine.
              </p>
              {runResponse.workflow.execution_result && (
                <div className="execution-result-box">
                  <h4>Execution Details</h4>
                  <p><strong>Status:</strong> {runResponse.workflow.execution_result.success ? 'Success' : 'Failure'}</p>
                  <p><strong>Message:</strong> {runResponse.workflow.execution_result.message}</p>
                  <pre className="result-pre">{JSON.stringify(runResponse.workflow.execution_result.result, null, 2)}</pre>
                </div>
              )}
            </div>
          )}

          {/* CONFIRM State */}
          {runResponse.workflow.autonomy_level === 'CONFIRM' && (
            <div className="workflow-action-state state-confirm">
              <div className="state-status-title text-warning">
                <HelpCircle className="status-icon" />
                <span>Waiting for User Confirmation</span>
              </div>
              <p className="state-desc text-muted">
                The agent proposes the action above. Because the risk is medium, you must confirm or reject this action.
              </p>
              
              {runResponse.workflow.status === 'AWAITING_CONFIRMATION' ? (
                <div className="action-buttons">
                  <button
                    onClick={() => handleRejectAction(runResponse.workflow.action_id)}
                    className="btn btn-outline-danger"
                    disabled={actionLoading}
                  >
                    Reject Action
                  </button>
                  <button
                    onClick={() => handleConfirmAction(runResponse.workflow.action_id)}
                    className="btn btn-warning"
                    disabled={actionLoading}
                  >
                    {actionLoading ? 'Executing...' : 'Confirm Action'}
                  </button>
                </div>
              ) : (
                <div className="post-action-status">
                  <p>
                    Status: <strong className="font-mono text-bold">{runResponse.workflow.status}</strong>
                  </p>
                  {runResponse.workflow.execution_result && (
                    <div className="execution-result-box mt-3">
                      <h4>Execution Details</h4>
                      <p><strong>Success:</strong> {runResponse.workflow.execution_result.success ? 'Yes' : 'No'}</p>
                      <p><strong>Message:</strong> {runResponse.workflow.execution_result.message}</p>
                      <pre className="result-pre">{JSON.stringify(runResponse.workflow.execution_result.result, null, 2)}</pre>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* FULL REVIEW State */}
          {runResponse.workflow.autonomy_level === 'FULL_REVIEW' && (
            <div className="workflow-action-state state-review">
              <div className="state-status-title text-danger">
                <AlertTriangle className="status-icon" />
                <span>⚠ Human Review Required</span>
              </div>
              <p className="state-desc text-muted">
                <strong>Important:</strong> This action has <strong>NOT</strong> been executed. It contains high risk parameters (exceeding threshold 6.5) and requires administrator approval.
              </p>

              {runResponse.workflow.status === 'PENDING_REVIEW' && runResponse.workflow.review_id ? (
                <div className="action-buttons">
                  <button
                    onClick={() => handleRejectReview(runResponse.workflow.review_id!)}
                    className="btn btn-danger"
                    disabled={actionLoading}
                  >
                    Reject
                  </button>
                  <button
                    onClick={() => handleApproveReview(runResponse.workflow.review_id!)}
                    className="btn btn-success"
                    disabled={actionLoading}
                  >
                    {actionLoading ? 'Approving...' : 'Approve & Execute'}
                  </button>
                </div>
              ) : (
                <div className="post-action-status">
                  <p>
                    Status: <strong className="font-mono text-bold">{runResponse.workflow.status}</strong>
                  </p>
                  {runResponse.workflow.execution_result && (
                    <div className="execution-result-box mt-3">
                      <h4>Execution Details</h4>
                      <p><strong>Success:</strong> {runResponse.workflow.execution_result.success ? 'Yes' : 'No'}</p>
                      <p><strong>Message:</strong> {runResponse.workflow.execution_result.message}</p>
                      <pre className="result-pre">{JSON.stringify(runResponse.workflow.execution_result.result, null, 2)}</pre>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
