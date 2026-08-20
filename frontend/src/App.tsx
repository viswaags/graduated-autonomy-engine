import React, { useEffect, useState } from 'react';
import { Sidebar } from './components/Sidebar';
import { AgentConsole } from './components/AgentConsole';
import { ReviewQueue } from './components/ReviewQueue';
import { AuditLogs } from './components/AuditLogs';
import { api } from './api';
import type { ReviewItem } from './api';
import './App.css';

const App: React.FC = () => {
  const [activeTab, setActiveTab] = useState<'console' | 'queue' | 'logs'>('console');
  const [reviewItems, setReviewItems] = useState<ReviewItem[]>([]);
  const [refreshTrigger, setRefreshTrigger] = useState<number>(0);

  const fetchReviewItems = async () => {
    try {
      const data = await api.getReviews();
      // Filter list of pending review items
      const pending = data.filter(item => item.status === 'PENDING');
      setReviewItems(pending);
    } catch (err) {
      console.error('Failed to retrieve reviews:', err);
    }
  };

  const handleStateChange = () => {
    fetchReviewItems();
    setRefreshTrigger(prev => prev + 1);
  };

  useEffect(() => {
    fetchReviewItems();
  }, []);

  const renderTabContent = () => {
    switch (activeTab) {
      case 'console':
        return <AgentConsole onWorkflowStateChange={handleStateChange} />;
      case 'queue':
        return (
          <ReviewQueue
            onWorkflowStateChange={handleStateChange}
            reviewItems={reviewItems}
            fetchReviewItems={fetchReviewItems}
          />
        );
      case 'logs':
        return <AuditLogs refreshTrigger={refreshTrigger} />;
      default:
        return <AgentConsole onWorkflowStateChange={handleStateChange} />;
    }
  };

  return (
    <>
      <Sidebar
        activeTab={activeTab}
        setActiveTab={setActiveTab}
        pendingReviewCount={reviewItems.length}
      />
      <main className="dashboard-main">
        {renderTabContent()}
      </main>
    </>
  );
};

export default App;
