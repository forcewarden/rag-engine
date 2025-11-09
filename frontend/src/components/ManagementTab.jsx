import { useState, useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useApp } from '../contexts/AppContext';
import { clickupAPI, googleAuthAPI, apiKeysAPI } from '../services/api';
import ConfirmDialog from './ConfirmDialog';

const ManagementTab = () => {
  const { showNotification } = useApp();
  const [searchParams, setSearchParams] = useSearchParams();
  
  // ClickUp API token settings
  const [clickupToken, setClickupToken] = useState('');
  const [clickupTokenPreview, setClickupTokenPreview] = useState('');
  const [hasClickupToken, setHasClickupToken] = useState(false);
  const [loadingClickupToken, setLoadingClickupToken] = useState(true);
  const [savingClickupToken, setSavingClickupToken] = useState(false);
  const [showClickupForm, setShowClickupForm] = useState(false);

  // Google Drive OAuth settings
  const [googleAuthStatus, setGoogleAuthStatus] = useState({
    authenticated: false,
    has_token: false,
    loading: true
  });
  const [connectingGoogle, setConnectingGoogle] = useState(false);
  const [disconnectingGoogle, setDisconnectingGoogle] = useState(false);
  
  // API Keys for notebooks
  const [apiKeys, setApiKeys] = useState([]);
  const [newKeyName, setNewKeyName] = useState('');
  const [newlyCreatedKey, setNewlyCreatedKey] = useState(null);
  const [isLoadingKeys, setIsLoadingKeys] = useState(false);
  const [isCreatingKey, setIsCreatingKey] = useState(false);
  const [showApiKeysForm, setShowApiKeysForm] = useState(false);
  
  // Confirm dialog state
  const [confirmDialog, setConfirmDialog] = useState({
    isOpen: false,
    title: '',
    message: '',
    onConfirm: null
  });

  useEffect(() => {
    loadClickupToken();
    loadGoogleAuthStatus();
    loadApiKeys();
  }, []);

  useEffect(() => {
    // Check if we're returning from Google OAuth callback
    if (searchParams.get('google_auth') === 'success') {
      // Reload status after successful auth
      setTimeout(() => {
        loadGoogleAuthStatus();
        // Clean up URL parameter
        const newSearchParams = new URLSearchParams(searchParams);
        newSearchParams.delete('google_auth');
        setSearchParams(newSearchParams, { replace: true });
      }, 500);
    }
  }, [searchParams, setSearchParams]);

  const loadClickupToken = async () => {
    setLoadingClickupToken(true);
    try {
      const response = await clickupAPI.getApiToken();
      if (response.success) {
        setHasClickupToken(response.has_token || false);
        setClickupTokenPreview(response.token_preview || '');
        setShowClickupForm(!response.has_token); // Show form if no token
      }
    } catch (err) {
      console.error('Failed to load ClickUp token:', err);
    } finally {
      setLoadingClickupToken(false);
    }
  };

  const handleSaveClickupToken = async (e) => {
    e.preventDefault();
    
    if (!clickupToken.trim()) {
      showNotification('Будь ласка, введіть API ключ', 'error');
      return;
    }

    setSavingClickupToken(true);
    try {
      const response = hasClickupToken 
        ? await clickupAPI.updateApiToken(clickupToken)
        : await clickupAPI.saveApiToken(clickupToken);

      if (response.success) {
        showNotification('ClickUp API ключ успішно збережено!', 'success');
        setClickupToken('');
        setShowClickupForm(false);
        loadClickupToken();
      } else {
        showNotification(`❌ Помилка: ${response.error}`, 'error');
      }
    } catch (err) {
      showNotification(`❌ Помилка з'єднання: ${err.message}`, 'error');
    } finally {
      setSavingClickupToken(false);
    }
  };

  const handleDeleteClickupToken = async () => {
    setConfirmDialog({
      isOpen: true,
      title: 'Видалити ClickUp API ключ?',
      message: 'Ви впевнені, що хочете видалити ClickUp API ключ?',
      onConfirm: async () => {
        setSavingClickupToken(true);
        try {
          const response = await clickupAPI.deleteApiToken();
          if (response.success) {
            showNotification('ClickUp API ключ успішно видалено!', 'success');
            setHasClickupToken(false);
            setClickupTokenPreview('');
            setClickupToken('');
            setShowClickupForm(true);
          } else {
            showNotification(`❌ Помилка: ${response.error}`, 'error');
          }
        } catch (err) {
          showNotification(`❌ Помилка з'єднання: ${err.message}`, 'error');
        } finally {
          setSavingClickupToken(false);
        }
      }
    });
  };

  const loadGoogleAuthStatus = async () => {
    setGoogleAuthStatus(prev => ({ ...prev, loading: true }));
    try {
      const response = await googleAuthAPI.status();
      if (response.success) {
        setGoogleAuthStatus({
          authenticated: response.authenticated || false,
          has_token: response.has_token || false,
          loading: false
        });
      }
    } catch (err) {
      console.error('Failed to load Google auth status:', err);
      setGoogleAuthStatus(prev => ({ ...prev, loading: false }));
    }
  };

  const handleConnectGoogle = async () => {
    setConnectingGoogle(true);
    try {
      const result = await googleAuthAPI.authorize();
      if (result.success && result.authorization_url) {
        // Store state in localStorage for verification after redirect
        if (result.state) {
          localStorage.setItem('google_oauth_state', result.state);
        }
        window.location.href = result.authorization_url;
      } else {
        showNotification('Не вдалося розпочати автентифікацію', 'error');
        setConnectingGoogle(false);
      }
    } catch (error) {
      console.error('Error starting Google auth:', error);
      showNotification('Не вдалося підключитися до Google', 'error');
      setConnectingGoogle(false);
    }
  };

  const handleDisconnectGoogle = async () => {
    setConfirmDialog({
      isOpen: true,
      title: 'Відключити Google Drive?',
      message: 'Ви впевнені, що хочете відключити Google Drive?',
      onConfirm: async () => {
        setDisconnectingGoogle(true);
        try {
          const response = await googleAuthAPI.disconnect();
          if (response.success) {
            showNotification('Google Drive успішно відключено!', 'success');
            loadGoogleAuthStatus();
          } else {
            showNotification(`❌ Помилка: ${response.error}`, 'error');
          }
        } catch (err) {
          showNotification(`❌ Помилка з'єднання: ${err.message}`, 'error');
        } finally {
          setDisconnectingGoogle(false);
        }
      }
    });
  };

  const loadApiKeys = async () => {
    setIsLoadingKeys(true);
    try {
      const response = await apiKeysAPI.list();
      if (response.success) {
        setApiKeys(response.api_keys || []);
      }
    } catch (error) {
      console.error('Error loading API keys:', error);
    } finally {
      setIsLoadingKeys(false);
    }
  };

  const handleCreateApiKey = async () => {
    if (isCreatingKey) return;
    
    setIsCreatingKey(true);
    try {
      const response = await apiKeysAPI.create(newKeyName.trim() || null);
      if (response.success) {
        setNewlyCreatedKey({
          key: response.api_key,
          preview: response.key_preview,
          name: response.name,
        });
        setNewKeyName('');
        await loadApiKeys();
        showNotification('API ключ створено успішно', 'success');
      } else {
        showNotification(`Помилка: ${response.error}`, 'error');
      }
    } catch (error) {
      showNotification(`Помилка створення ключа: ${error.message}`, 'error');
    } finally {
      setIsCreatingKey(false);
    }
  };

  const handleDeleteApiKey = async (keyId) => {
    setConfirmDialog({
      isOpen: true,
      title: 'Видалити API ключ?',
      message: 'Ви впевнені, що хочете видалити цей API ключ?',
      onConfirm: async () => {
        try {
          const response = await apiKeysAPI.delete(keyId);
          if (response.success) {
            await loadApiKeys();
            showNotification('API ключ видалено', 'success');
          } else {
            showNotification(`Помилка: ${response.error}`, 'error');
          }
        } catch (error) {
          showNotification(`Помилка видалення: ${error.message}`, 'error');
        }
      }
    });
  };

  const copyToClipboard = (text) => {
    navigator.clipboard.writeText(text).then(() => {
      showNotification('Скопійовано в буфер обміну', 'success');
    }).catch(() => {
      showNotification('Не вдалося скопіювати', 'error');
    });
  };

  const formatDate = (dateString) => {
    if (!dateString) return 'Ніколи';
    const date = new Date(dateString);
    return date.toLocaleString('uk-UA', {
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    });
  };

  return (
    <div className="flex-1 overflow-y-auto bg-white">
      {/* Header */}
      <div className="border-b border-gray-200 px-8 py-6">
        <h2 className="text-2xl font-normal text-gray-900">Settings</h2>
        <p className="text-sm text-gray-600 mt-1">Manage your integrations and API keys</p>
      </div>

      {/* Settings Content */}
      <div className="max-w-5xl mx-auto px-8 py-12">
        {/* Integrations Section */}
        <div className="mb-12">
          <div className="mb-6">
            <h3 className="text-lg font-normal text-gray-900 mb-2">Integrations</h3>
            <p className="text-sm text-gray-500">Connect external services to import content into your notebooks</p>
          </div>

          <div className="space-y-4">
            {/* ClickUp Integration Card */}
            <div className="bg-white rounded-lg border border-gray-200 overflow-hidden hover:shadow-sm transition-shadow">
              <div 
                className="p-6 cursor-pointer"
                onClick={() => setShowClickupForm(!showClickupForm)}
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-4 flex-1">
                    <div className={`w-12 h-12 rounded-lg flex items-center justify-center flex-shrink-0 transition-colors ${
                      hasClickupToken ? 'bg-purple-100' : 'bg-gray-50'
                    }`}>
                      <svg className={`w-6 h-6 ${hasClickupToken ? 'text-purple-600' : 'text-gray-400'}`} fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M15 7a2 2 0 012 2m4 0a6 6 0 01-7.743 5.743L11 17H9v2H7v2H4a1 1 0 01-1-1v-2.586a1 1 0 01.293-.707l5.964-5.964A6 6 0 1121 9z" />
                      </svg>
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-3 mb-1">
                        <h4 className="text-base font-normal text-gray-900">ClickUp</h4>
                        {!loadingClickupToken && (
                          <div className={`flex items-center gap-1.5 px-2 py-0.5 rounded-full text-xs font-medium ${
                            hasClickupToken 
                              ? 'bg-green-100 text-green-700' 
                              : 'bg-gray-100 text-gray-600'
                          }`}>
                            <div className={`w-1.5 h-1.5 rounded-full ${
                              hasClickupToken ? 'bg-green-500' : 'bg-gray-400'
                            }`}></div>
                            {hasClickupToken ? 'Connected' : 'Not connected'}
                          </div>
                        )}
                      </div>
                      <p className="text-sm text-gray-500">
                        Import tasks, attachments, and documents from ClickUp workspaces
                      </p>
                      {hasClickupToken && (
                        <div className="mt-2 text-xs text-gray-400 font-mono">
                          {clickupTokenPreview}
                        </div>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    {hasClickupToken && (
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          handleDeleteClickupToken();
                        }}
                        disabled={savingClickupToken}
                        className="px-3 py-1.5 text-xs text-gray-600 hover:text-gray-900 hover:bg-gray-50 rounded transition-colors disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
                      >
                        Remove
                      </button>
                    )}
                    <svg 
                      className={`w-5 h-5 text-gray-400 transition-transform ${showClickupForm ? 'rotate-180' : ''}`} 
                      fill="none" 
                      stroke="currentColor" 
                      viewBox="0 0 24 24"
                    >
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
                    </svg>
                  </div>
                </div>
              </div>

              {showClickupForm && (
                <div className="border-t border-gray-100 bg-gray-50 px-6 py-5">
                  {loadingClickupToken ? (
                    <div className="flex items-center justify-center py-4">
                      <div className="w-5 h-5 border-2 border-gray-400 border-t-transparent rounded-full animate-spin"></div>
                      <span className="ml-3 text-sm text-gray-600">Loading...</span>
                    </div>
                  ) : (
                    <form onSubmit={handleSaveClickupToken} className="space-y-4">
                      <div>
                        <label htmlFor="clickup-api-token" className="block text-sm font-normal text-gray-900 mb-2">
                          API Key <span className="text-gray-500">*</span>
                        </label>
                        <div className="relative">
                          <input
                            type="password"
                            id="clickup-api-token"
                            value={clickupToken}
                            onChange={(e) => setClickupToken(e.target.value)}
                            placeholder="pk_xxxxxxxxxxxxxxxxxxxx"
                            required
                            className="w-full px-4 py-2.5 border border-gray-200 rounded-lg focus:outline-none focus:border-gray-400 text-sm font-mono bg-white"
                          />
                        </div>
                        <div className="mt-2 space-y-1">
                          <p className="text-xs text-gray-500">
                            Get your API key from ClickUp: Settings → Apps → API
                          </p>
                          <a 
                            href="https://app.clickup.com/settings/apps" 
                            target="_blank" 
                            rel="noopener noreferrer"
                            className="text-xs text-blue-600 hover:text-blue-800 underline inline-flex items-center gap-1 cursor-pointer"
                          >
                            Open ClickUp Settings
                            <svg className="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14" />
                            </svg>
                          </a>
                        </div>
                      </div>
                      
                      <div className="flex gap-3 pt-2">
                        <button 
                          type="submit" 
                          className="px-5 py-2.5 bg-gray-900 text-white rounded-lg hover:bg-gray-800 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer transition-colors text-sm font-normal"
                          disabled={savingClickupToken}
                        >
                          {savingClickupToken ? (
                            <span className="flex items-center gap-2">
                              <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin"></div>
                              Saving...
                            </span>
                          ) : (
                            hasClickupToken ? 'Update Key' : 'Save Key'
                          )}
                        </button>
                        <button 
                          type="button" 
                          className="px-5 py-2.5 text-gray-600 hover:text-gray-900 text-sm font-normal transition-colors cursor-pointer disabled:cursor-not-allowed"
                          onClick={() => {
                            setShowClickupForm(false);
                            setClickupToken('');
                          }}
                          disabled={savingClickupToken}
                        >
                          Cancel
                        </button>
                      </div>
                    </form>
                  )}
                </div>
              )}
            </div>

            {/* Google Drive Integration Card */}
            <div className="bg-white rounded-lg border border-gray-200 overflow-hidden hover:shadow-sm transition-shadow">
              <div className="p-6">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-4 flex-1">
                    <div className={`w-12 h-12 rounded-lg flex items-center justify-center flex-shrink-0 transition-colors ${
                      googleAuthStatus.authenticated ? 'bg-blue-100' : 'bg-gray-50'
                    }`}>
                      <svg className={`w-6 h-6 ${googleAuthStatus.authenticated ? 'text-blue-600' : 'text-gray-400'}`} fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M7 21a4 4 0 01-4-4V5a2 2 0 012-2h4a2 2 0 012 2v12a4 4 0 01-4 4zm0 0h12a2 2 0 002-2v-4a2 2 0 00-2-2h-2.343M11 7.343l1.657-1.657a2 2 0 012.828 0l2.829 2.829a2 2 0 010 2.828l-8.486 8.485M7 17h.01" />
                      </svg>
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-3 mb-1">
                        <h4 className="text-base font-normal text-gray-900">Google Drive</h4>
                        {!googleAuthStatus.loading && (
                          <div className={`flex items-center gap-1.5 px-2 py-0.5 rounded-full text-xs font-medium ${
                            googleAuthStatus.authenticated 
                              ? 'bg-green-100 text-green-700' 
                              : 'bg-gray-100 text-gray-600'
                          }`}>
                            <div className={`w-1.5 h-1.5 rounded-full ${
                              googleAuthStatus.authenticated ? 'bg-green-500' : 'bg-gray-400'
                            }`}></div>
                            {googleAuthStatus.authenticated ? 'Connected' : 'Not connected'}
                          </div>
                        )}
                      </div>
                      <p className="text-sm text-gray-500">
                        Import files and documents from your Google Drive account
                      </p>
                      {googleAuthStatus.authenticated && (
                        <p className="mt-1 text-xs text-gray-400">
                          Connected to your Google account
                        </p>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    {googleAuthStatus.loading ? (
                      <div className="w-5 h-5 border-2 border-gray-400 border-t-transparent rounded-full animate-spin"></div>
                    ) : googleAuthStatus.authenticated ? (
                      <button
                        onClick={handleDisconnectGoogle}
                        disabled={disconnectingGoogle}
                        className="px-4 py-2 text-sm text-gray-600 hover:text-gray-900 hover:bg-gray-50 rounded transition-colors disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
                      >
                        {disconnectingGoogle ? 'Disconnecting...' : 'Disconnect'}
                      </button>
                    ) : (
                      <button
                        onClick={handleConnectGoogle}
                        disabled={connectingGoogle}
                        className="px-4 py-2 bg-gray-900 text-white rounded text-sm hover:bg-gray-800 transition-colors disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
                      >
                        {connectingGoogle ? 'Connecting...' : 'Connect'}
                      </button>
                    )}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* API Keys Section */}
        <div className="mb-12">
          <div className="mb-6">
            <h3 className="text-lg font-normal text-gray-900 mb-2">API Keys</h3>
            <p className="text-sm text-gray-500">Create API keys to access your notebooks via the public API</p>
          </div>

          <div className="bg-white rounded-lg border border-gray-200 overflow-hidden">
            <div 
              className="p-6 cursor-pointer"
              onClick={() => setShowApiKeysForm(!showApiKeysForm)}
            >
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-4 flex-1">
                  <div className="w-12 h-12 rounded-lg flex items-center justify-center flex-shrink-0 bg-gray-50">
                    <svg className="w-6 h-6 text-gray-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M15 7a2 2 0 012 2m4 0a6 6 0 01-7.743 5.743L11 17H9v2H7v2H4a1 1 0 01-1-1v-2.586a1 1 0 01.293-.707l5.964-5.964A6 6 0 1121 9z" />
                    </svg>
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-3 mb-1">
                      <h4 className="text-base font-normal text-gray-900">Notebook API Keys</h4>
                      {!isLoadingKeys && (
                        <div className="flex items-center gap-1.5 px-2 py-0.5 rounded-full text-xs font-medium bg-gray-100 text-gray-600">
                          <div className="w-1.5 h-1.5 rounded-full bg-gray-400"></div>
                          {apiKeys.length} {apiKeys.length === 1 ? 'key' : 'keys'}
                        </div>
                      )}
                    </div>
                    <p className="text-sm text-gray-500">
                      Manage API keys for accessing notebooks through the REST API
                    </p>
                  </div>
                </div>
                <svg 
                  className={`w-5 h-5 text-gray-400 transition-transform ${showApiKeysForm ? 'rotate-180' : ''}`} 
                  fill="none" 
                  stroke="currentColor" 
                  viewBox="0 0 24 24"
                >
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
                </svg>
              </div>
            </div>

            {showApiKeysForm && (
              <div className="border-t border-gray-100 bg-gray-50 px-6 py-5">
                {/* Newly created key display */}
                {newlyCreatedKey && (
                  <div className="mb-6 p-4 bg-yellow-50 border border-yellow-200 rounded-lg">
                    <div className="flex items-start justify-between mb-2">
                      <div className="flex-1">
                        <p className="text-sm font-medium text-yellow-900 mb-2">
                          ⚠️ Збережіть цей ключ зараз - він більше не буде показаний!
                        </p>
                        <div className="flex items-center gap-2">
                          <code className="flex-1 px-3 py-2 bg-white border border-yellow-300 rounded text-sm font-mono text-gray-900 break-all">
                            {newlyCreatedKey.key}
                          </code>
                          <button
                            type="button"
                            onClick={() => copyToClipboard(newlyCreatedKey.key)}
                            className="px-3 py-2 text-sm font-medium text-yellow-900 bg-yellow-100 border border-yellow-300 rounded hover:bg-yellow-200 transition-colors cursor-pointer"
                          >
                            Копіювати
                          </button>
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => setNewlyCreatedKey(null)}
                        className="text-yellow-600 hover:text-yellow-800 cursor-pointer"
                      >
                        <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                        </svg>
                      </button>
                    </div>
                  </div>
                )}

                {/* Create new key */}
                <div className="mb-6 p-4 border border-gray-200 rounded-lg bg-white">
                  <label htmlFor="new-key-name" className="block text-sm font-medium text-gray-900 mb-3">
                    Створити новий API ключ
                  </label>
                  <div className="flex items-end gap-2">
                    <div className="flex-1">
                      <label htmlFor="new-key-name-input" className="block text-xs font-normal text-gray-600 mb-1.5">
                        Назва ключа (необов'язково)
                      </label>
                      <input
                        type="text"
                        id="new-key-name-input"
                        value={newKeyName}
                        onChange={(e) => setNewKeyName(e.target.value)}
                        disabled={isCreatingKey}
                        placeholder="Наприклад: Production API"
                        className="w-full px-4 py-2 border border-gray-200 rounded-lg focus:outline-none focus:border-gray-400 disabled:bg-gray-100 text-sm"
                      />
                    </div>
                    <button
                      type="button"
                      onClick={handleCreateApiKey}
                      disabled={isCreatingKey}
                      className="px-4 py-2 text-sm font-medium text-white bg-gray-900 rounded-lg hover:bg-gray-800 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer transition-colors"
                    >
                      {isCreatingKey ? 'Створення...' : 'Створити'}
                    </button>
                  </div>
                </div>

                {/* List of keys */}
                <div>
                  <h4 className="text-sm font-medium text-gray-900 mb-3">Ваші API ключі</h4>
                  {isLoadingKeys ? (
                    <div className="text-center py-8 text-gray-500 text-sm">Завантаження...</div>
                  ) : apiKeys.length === 0 ? (
                    <div className="text-center py-8 text-gray-500 text-sm border border-gray-200 rounded-lg bg-white">
                      <p className="mb-1">У вас немає API ключів</p>
                      <p className="text-xs">Створіть перший ключ вище</p>
                    </div>
                  ) : (
                    <div className="space-y-2">
                      {apiKeys.map((key) => (
                        <div
                          key={key.id}
                          className={`flex items-center justify-between p-4 border rounded-lg ${
                            key.is_active ? 'border-gray-200 bg-white hover:border-gray-300' : 'border-gray-100 bg-gray-50 opacity-60'
                          } transition-colors`}
                        >
                          <div className="flex-1 min-w-0">
                            <div className="flex items-center gap-2 mb-2">
                              <code className="text-sm font-mono text-gray-900">
                                {key.key_preview}
                              </code>
                              {!key.is_active && (
                                <span className="text-xs text-gray-500">(видалено)</span>
                              )}
                            </div>
                            <div className="flex flex-wrap items-center gap-4 text-xs text-gray-500">
                              {key.name && (
                                <span className="font-medium text-gray-700">{key.name}</span>
                              )}
                              <span>Створено: {formatDate(key.created_at)}</span>
                              {key.last_used_at && (
                                <span>Останнє використання: {formatDate(key.last_used_at)}</span>
                              )}
                              {!key.last_used_at && (
                                <span className="text-gray-400">Ще не використовувався</span>
                              )}
                            </div>
                          </div>
                          {key.is_active && (
                            <button
                              type="button"
                              onClick={() => handleDeleteApiKey(key.id)}
                              className="ml-4 px-3 py-1.5 text-sm text-red-600 hover:text-red-800 hover:bg-red-50 rounded transition-colors cursor-pointer"
                            >
                              Видалити
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
      
      {/* Confirm Dialog */}
      <ConfirmDialog
        isOpen={confirmDialog.isOpen}
        onClose={() => setConfirmDialog({ isOpen: false, title: '', message: '', onConfirm: null })}
        onConfirm={confirmDialog.onConfirm || (() => {})}
        title={confirmDialog.title}
        message={confirmDialog.message}
        confirmText="Підтвердити"
        cancelText="Скасувати"
        variant="danger"
      />
    </div>
  );
};

export default ManagementTab;
