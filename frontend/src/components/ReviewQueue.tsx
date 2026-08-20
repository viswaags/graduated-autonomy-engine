import React, { useEffect, useState } from 'react';
import { Shield, Check, X, Eye } from 'lucide-react';
import { api } from '../api';
import type { ReviewItem } from '../api';

interface ReviewQueueProps {
  onWorkflowStateChange: () => void;
  reviewItems: ReviewItem[];
  fetchReviewItems: () => Promise<void>;
}

export const ReviewQueue: React.FC<ReviewQueueProps> = ({
  onWorkflowStateChange,
  reviewItems,
  fetchReviewItems,
}) => {
  const [selectedItem, setSelectedItem] = useState<ReviewItem | null>(null);
  const [loading, setLoading] = useState(false);
  const [actionLoading, setActionLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = async () => {
      setLoading(true);
      setError(null);
      try {
        await fetchReviewItems();
      } catch (err: any) {
        setError('Failed to fetch review items.');
      } finally {
        setLoading(false);
      }
    };
    load();
  }, []);

  const handleApprove = async (reviewId: string) => {
    setActionLoading(true);
    setError(null);
    try {
      await api.approveReview(reviewId);
      setSelectedItem(null);
      await fetchReviewItems();
      onWorkflowStateChange();
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to approve review.');
    } finally {
      setActionLoading(false);
    }
  };

  const handleReject = async (reviewId: string) => {
    setActionLoading(true);
    setError(null);
    try {
      await api.rejectReview(reviewId);
      setSelectedItem(null);
      await fetchReviewItems();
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

  return (
    <div className="tab-pane">
      <div className="section-header">
        <h1>Review Queue</h1>
        <p>Analyze and resolve pending high-risk actions submitted to the engine.</p>
      </div>

      {error && (
        <div className="alert alert-error">
          <div className="alert-body">
            <p>{error}</p>
          </div>
        </div>
      )}

      {loading ? (
        <div className="loading-state">
          <span className="spinner"></span> Loading review queue...
        </div>
      ) : reviewItems.length === 0 ? (
        <div className="empty-state">
          <Shield size={48} className="empty-icon text-muted" />
          <h3>Queue is Empty</h3>
          <p>No agent actions are currently pending administrator review.</p>
        </div>
      ) : (
        <div className="queue-layout">
          {/* Review List */}
          <div className="queue-list-panel flex-col">
            <h3>Pending Review Items ({reviewItems.length})</h3>
            <div className="review-list">
              {reviewItems.map((item) => (
                <div
                  key={item.review_id}
                  onClick={() => setSelectedItem(item)}
                  className={`review-list-item ${selectedItem?.review_id === item.review_id ? 'active' : ''}`}
                >
                  <div className="item-row">
                    <span className="item-action font-mono badge badge-info">{item.preview.action}</span>
                    <span className={`badge ${getRiskColor(item.risk_level)}`}>{item.risk_level}</span>
                  </div>
                  <div className="item-row mt-2">
                    <span className="item-target">Target: <strong className="font-mono">{item.preview.target}</strong></span>
                    <span className="item-score font-mono text-muted">Risk Score: {item.risk_score.toFixed(1)}</span>
                  </div>
                  <div className="item-row mt-2 text-xs text-muted flex-between">
                    <span>Status: <span className="font-bold text-warning uppercase">{item.status}</span></span>
                    <span>Created: N/A</span>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Details Panel */}
          <div className="queue-details-panel">
            {selectedItem ? (
              <div className="card details-card">
                <div className="details-header">
                  <h2>Review Action Details</h2>
                  <span className={`badge ${getRiskColor(selectedItem.risk_level)}`}>
                    {selectedItem.risk_level} Risk (Score {selectedItem.risk_score.toFixed(1)})
                  </span>
                </div>

                <div className="details-body">
                  <div className="detail-field">
                    <span className="field-label">Action Description</span>
                    <p className="field-value italic text-lg">"{selectedItem.preview.description}"</p>
                  </div>

                  <div className="detail-row-grid">
                    <div className="detail-field">
                      <span className="field-label">Action Type</span>
                      <span className="field-value font-mono font-bold badge badge-info">{selectedItem.preview.action}</span>
                    </div>
                    <div className="detail-field">
                      <span className="field-label">Target Table / Resource</span>
                      <span className="field-value font-mono font-bold">{selectedItem.preview.target}</span>
                    </div>
                  </div>

                  <div className="detail-field mt-3">
                    <span className="field-label">Parameters JSON</span>
                    <pre className="parameters-pre">
                      {JSON.stringify(selectedItem.preview.parameters, null, 2)}
                    </pre>
                  </div>

                  <div className="detail-field mt-3">
                    <span className="field-label">Workflow Status</span>
                    <div className="status-indicator">
                      <span className="status-dot warning-dot"></span>
                      <span className="font-bold uppercase text-warning">{selectedItem.status}</span>
                    </div>
                  </div>
                </div>

                <div className="details-actions">
                  <button
                    onClick={() => handleReject(selectedItem.review_id)}
                    className="btn btn-danger"
                    disabled={actionLoading}
                  >
                    <X size={16} /> Reject Action
                  </button>
                  <button
                    onClick={() => handleApprove(selectedItem.review_id)}
                    className="btn btn-success"
                    disabled={actionLoading}
                  >
                    <Check size={16} /> Approve &amp; Execute
                  </button>
                </div>
              </div>
            ) : (
              <div className="card select-placeholder-card">
                <Eye size={48} className="placeholder-icon text-muted" />
                <h3>Select an Item</h3>
                <p>Click on any pending review request from the list to view its complete parameters and execute governance options.</p>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
