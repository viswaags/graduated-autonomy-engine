import axios from 'axios';

// API endpoints proxy configuration (mapped through Vite)
const API = axios.create({
  baseURL: '',
});

export type ActionType = 'READ' | 'UPDATE' | 'DELETE' | 'BULK_DELETE';

export interface AgentActionCreate {
  action_type: ActionType;
  description: string;
  target: string;
  parameters: Record<string, any>;
  confidence: number | null;
}

export interface ResolvedProperties {
  original_record_count: number | null;
  resolved_record_count: number | null;
  original_regulatory_category: string | null;
  resolved_regulatory_category: string | null;
  resolution_source: string;
  record_count_resolved: boolean;
  regulatory_category_resolved: boolean;
}

export interface ResolvedAction {
  action_type: ActionType;
  description: string;
  target: string;
  parameters: Record<string, any>;
  confidence: number | null;
  original_parameters: Record<string, any>;
  resolved_properties: ResolvedProperties;
}

export interface DimensionScores {
  reversibility: number;
  data_scope: number;
  regulatory: number;
}

export interface RiskAssessment {
  base_risk: number;
  final_risk: number;
  risk_level: 'LOW' | 'MEDIUM' | 'HIGH';
  autonomy_level: 'AUTONOMOUS' | 'CONFIRM' | 'FULL_REVIEW';
  dimension_scores: DimensionScores;
  confidence: number | null;
  confidence_escalated: boolean;
  explanation: string[];
}

export interface ActionPreview {
  action: string;
  target: string;
  description: string;
  parameters: Record<string, any>;
}

export interface ExecutionResult {
  success: boolean;
  action_id: string;
  message: string;
  result: Record<string, any>;
}

export interface WorkflowResponse {
  status: 'EXECUTED' | 'AWAITING_CONFIRMATION' | 'PENDING_REVIEW' | 'REJECTED';
  action_id: string;
  risk_score: number;
  risk_level: 'LOW' | 'MEDIUM' | 'HIGH';
  autonomy_level: 'AUTONOMOUS' | 'CONFIRM' | 'FULL_REVIEW';
  risk_assessment: RiskAssessment;
  preview: ActionPreview | null;
  execution_result: ExecutionResult | null;
  review_id: string | null;
  message: string;
}

export interface AgentRunResponse {
  proposed_action: AgentActionCreate;
  resolved_action: ResolvedAction;
  workflow: WorkflowResponse;
}

export interface ReviewItem {
  review_id: string;
  action_id: string;
  status: string;
  risk_score: number;
  risk_level: 'LOW' | 'MEDIUM' | 'HIGH';
  autonomy_level: 'AUTONOMOUS' | 'CONFIRM' | 'FULL_REVIEW';
  preview: ActionPreview;
}

export interface AuditRecord {
  id: string;
  action_id: string;
  event_type: string;
  timestamp: string;
  action_type: string;
  target: string;
  risk_score: number;
  risk_level: 'LOW' | 'MEDIUM' | 'HIGH';
  autonomy_level: 'AUTONOMOUS' | 'CONFIRM' | 'FULL_REVIEW';
  workflow_status: string;
  confidence: number | null;
  confidence_escalated: boolean;
  risk_breakdown: Record<string, any>;
  explanation: string[];
  resolved_properties: Record<string, any> | null;
}

export interface HealthStatus {
  status: 'healthy' | 'unhealthy';
  service: string;
  environment: string;
  database: 'connected' | 'disconnected';
}

// API methods
export const api = {
  getHealth: async (): Promise<HealthStatus> => {
    const { data } = await API.get<HealthStatus>('/health');
    return data;
  },

  runAgent: async (message: string): Promise<AgentRunResponse> => {
    const { data } = await API.post<AgentRunResponse>('/agent/run', { message });
    return data;
  },

  confirmAction: async (actionId: string): Promise<WorkflowResponse> => {
    const { data } = await API.post<WorkflowResponse>(`/actions/${actionId}/confirm`);
    return data;
  },

  rejectAction: async (actionId: string): Promise<WorkflowResponse> => {
    const { data } = await API.post<WorkflowResponse>(`/actions/${actionId}/reject`);
    return data;
  },

  getReviews: async (): Promise<ReviewItem[]> => {
    const { data } = await API.get<ReviewItem[]>('/reviews');
    return data;
  },

  approveReview: async (reviewId: string): Promise<WorkflowResponse> => {
    const { data } = await API.post<WorkflowResponse>(`/reviews/${reviewId}/approve`);
    return data;
  },

  rejectReview: async (reviewId: string): Promise<WorkflowResponse> => {
    const { data } = await API.post<WorkflowResponse>(`/reviews/${reviewId}/reject`);
    return data;
  },

  getAuditLogs: async (params?: {
    action_id?: string;
    event_type?: string;
    autonomy_level?: string;
    risk_level?: string;
  }): Promise<AuditRecord[]> => {
    const { data } = await API.get<AuditRecord[]>('/audit', { params });
    return data;
  },

  getAuditLog: async (auditId: string): Promise<AuditRecord> => {
    const { data } = await API.get<AuditRecord>(`/audit/${auditId}`);
    return data;
  },
};
