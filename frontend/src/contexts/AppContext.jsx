import { createContext, useContext, useState, useCallback, useEffect } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';

const AppContext = createContext();

export const useApp = () => {
  const context = useContext(AppContext);
  if (!context) {
    throw new Error('useApp must be used within AppProvider');
  }
  return context;
};

// Map URL paths to tab names
const pathToTab = {
  '/notebooks': 'chat',
  '/create-notebook': 'create-notebook',
  '/settings': 'management',
};

// Map tab names to URL paths
const tabToPath = {
  'chat': '/notebooks',
  'create-notebook': '/create-notebook',
  'management': '/settings',
};

export const AppProvider = ({ children }) => {
  const location = useLocation();
  const navigate = useNavigate();
  const [notification, setNotification] = useState(null);
  const [selectedCorpus, setSelectedCorpus] = useState(null);

  // Derive current tab from URL
  const getCurrentTabFromPath = useCallback(() => {
    const path = location.pathname;
    if (path.startsWith('/notebooks/')) {
      return 'chat'; // Notebook detail pages
    }
    return pathToTab[path] || 'chat';
  }, [location.pathname]);

  const currentTab = getCurrentTabFromPath();

  const showNotification = useCallback((message, type = 'success') => {
    setNotification({ message, type });
    
    // Auto-hide after 5 seconds
    setTimeout(() => {
      setNotification(null);
    }, 5000);
  }, []);

  const hideNotification = useCallback(() => {
    setNotification(null);
  }, []);

  const switchTab = useCallback((tabName) => {
    const path = tabToPath[tabName] || '/notebooks';
    navigate(path);
  }, [navigate]);
  
  const value = {
    currentTab,
    switchTab,
    notification,
    showNotification,
    hideNotification,
    selectedCorpus,
    setSelectedCorpus,
  };

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
};



