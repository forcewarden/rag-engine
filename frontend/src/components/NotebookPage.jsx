import { useState, useEffect, useRef } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { useApp } from '../contexts/AppContext';
import { notebookAPI, queryAPI, corporaAPI } from '../services/api';
import AddDocumentsModal from './AddDocumentsModal';
import SettingsModal from './SettingsModal';
import ConfirmDialog from './ConfirmDialog';
import ReactMarkdown from 'react-markdown';

const NotebookPage = () => {
  const { id: notebookUuid } = useParams();
  const navigate = useNavigate();
  const { showNotification } = useApp();
  
  const [notebook, setNotebook] = useState(null);
  const [documents, setDocuments] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isPolling, setIsPolling] = useState(true);
  
  // Chat state
  const [messages, setMessages] = useState([]);
  const [inputText, setInputText] = useState('');
  const [isQuerying, setIsQuerying] = useState(false);
  const messagesEndRef = useRef(null);
  
  // File upload state
  const [isUploading, setIsUploading] = useState(false);
  const [showAddModal, setShowAddModal] = useState(false);
  const [showSettingsModal, setShowSettingsModal] = useState(false);
  const [deletingDocs, setDeletingDocs] = useState({});
  const isLoadingRef = useRef(false);
  const lastNotebookUuidRef = useRef(null);
  
  // Confirm dialog state
  const [confirmDialog, setConfirmDialog] = useState({
    isOpen: false,
    title: '',
    message: '',
    onConfirm: null
  });

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  };

  // Load notebook data
  const loadNotebook = async () => {
    // Prevent concurrent calls
    if (isLoadingRef.current) return;
    
    isLoadingRef.current = true;
    
    try {
      const response = await notebookAPI.getById(notebookUuid);
      
      if (response.success) {
        const loadedDocuments = response.notebook.documents || [];
        console.log('loadNotebook: loaded documents:', loadedDocuments.length, loadedDocuments);
        setNotebook(response.notebook);
        setDocuments(loadedDocuments);
        
        // Check if all documents are processed
        const allProcessed = loadedDocuments.every(
          doc => doc.status === 'completed' || doc.status === 'failed'
        );
        
        if (allProcessed) {
          setIsPolling(false);
        }
      } else {
        showNotification(`Помилка завантаження блокноту: ${response.error}`, 'error');
        navigate('/notebooks');
      }
    } catch (error) {
      showNotification(`Помилка: ${error.message}`, 'error');
      navigate('/notebooks');
    } finally {
      isLoadingRef.current = false;
      setIsLoading(false);
    }
  };

  // Initial load
  useEffect(() => {
    // Only load if notebookUuid changed (prevents double call in StrictMode)
    if (lastNotebookUuidRef.current === notebookUuid) return;
    lastNotebookUuidRef.current = notebookUuid;
    
    loadNotebook();
  }, [notebookUuid]);

  // Polling for document status updates
  useEffect(() => {
    if (!isPolling) return;

    let isPollingActive = true;
    let pollTimeoutId = null;

    const poll = async () => {
      if (!isPollingActive) return;
      
      try {
        const response = await notebookAPI.getStatus(notebookUuid);
        
        // Check if polling was stopped
        if (!isPollingActive) return;
        
        if (response.success) {
          setDocuments(response.documents || []);
          
          // Update notebook ready status immediately when ready
          if (response.is_ready) {
            setNotebook(prev => {
              if (prev && !prev.is_ready) {
                return { ...prev, is_ready: true };
              }
              return prev;
            });
          }
          
          // Stop polling if all documents are processed
          if (response.is_ready || response.processing_count === 0) {
            setIsPolling(false);
            isPollingActive = false;
            // Reload notebook data to ensure all fields are up to date
            if (response.is_ready) {
              // Small delay to ensure state is updated before reload
              setTimeout(() => {
                loadNotebook();
              }, 100);
            }
          } else if (isPollingActive) {
            // Schedule next poll
            pollTimeoutId = setTimeout(poll, 2000);
          }
        }
      } catch (error) {
        console.error('Polling error:', error);
        // Schedule next poll even on error (with delay)
        if (isPollingActive) {
          pollTimeoutId = setTimeout(poll, 2000);
        }
      }
    };

    // Start polling immediately
    poll();

    return () => {
      isPollingActive = false;
      if (pollTimeoutId) {
        clearTimeout(pollTimeoutId);
      }
    };
  }, [notebookUuid, isPolling]);

  // Scroll to bottom when messages change
  useEffect(() => {
    scrollToBottom();
  }, [messages]);

  const getStatusIcon = (status) => {
    const icons = {
      'pending': '⏳',
      'uploading': '📤',
      'processing': '⚙️',
      'completed': '✅',
      'failed': '❌',
      'uploaded': '✅'
    };
    return icons[status] || '❓';
  };

  const getStatusText = (status) => {
    const texts = {
      'pending': 'Очікує',
      'uploading': 'Завантажується',
      'processing': 'Обробляється',
      'completed': 'Завершено',
      'failed': 'Помилка',
      'uploaded': 'Завершено'
    };
    return texts[status] || status;
  };

  const getStatusClass = (status) => {
    if (status === 'completed' || status === 'uploaded') return 'status-completed';
    if (status === 'failed') return 'status-failed';
    if (status === 'uploading' || status === 'processing') return 'status-processing';
    return 'status-pending';
  };

  const getFileIcon = (doc) => {
    // Check if document is from ClickUp
    if (doc.source_url && doc.source_url.includes('clickup.com')) {
      return '📎'; // ClickUp icon
    }
    const filename = doc.filename || '';
    const ext = filename.split('.').pop().toLowerCase();
    const icons = {
      'pdf': '📕',
      'txt': '📄',
      'md': '📝',
      'doc': '📘',
      'docx': '📘'
    };
    return icons[ext] || '📄';
  };

  const getDisplayName = (doc) => {
    // For ClickUp documents, show filename (which contains page name) instead of URL
    if (doc.source_url && doc.source_url.includes('clickup.com')) {
      return doc.filename;
    }
    // For Google Drive documents, show filename instead of URL
    if (doc.source_url && doc.source_url.includes('drive.google.com')) {
      return doc.filename;
    }
    // For other documents with source_url, display URL instead of filename
    if (doc.source_url) {
      // Truncate URL for display
      const url = doc.source_url;
      if (url.length > 50) {
        return url.substring(0, 47) + '...';
      }
      return url;
    }
    return doc.filename;
  };

  const formatFileSize = (bytes) => {
    if (!bytes) return 'N/A';
    if (bytes === 0) return '0 Bytes';
    const k = 1024;
    const sizes = ['Bytes', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return Math.round(bytes / Math.pow(k, i) * 100) / 100 + ' ' + sizes[i];
  };

  const handleAddFiles = () => {
    setShowAddModal(true);
  };

  const handleCloseModal = () => {
    setShowAddModal(false);
  };

  const handleDeleteDocument = async (e, documentId, documentName) => {
    e.stopPropagation();
    
    setConfirmDialog({
      isOpen: true,
      title: 'Видалити документ?',
      message: `Ви впевнені, що хочете видалити документ "${documentName}"? Ця дія незворотна і документ буде видалено з RAG системи.`,
      onConfirm: async () => {
        setDeletingDocs(prev => ({ ...prev, [documentId]: true }));
        try {
          const response = await notebookAPI.deleteDocument(notebookUuid, documentId);
          if (response.success) {
            showNotification(`Документ "${documentName}" успішно видалено!`, 'success');
            // Reload notebook data to refresh document list
            await loadNotebook();
          } else {
            showNotification(`❌ Помилка видалення: ${response.error}`, 'error');
          }
        } catch (err) {
          showNotification(`❌ Помилка з'єднання: ${err.message}`, 'error');
        } finally {
          setDeletingDocs(prev => {
            const newState = { ...prev };
            delete newState[documentId];
            return newState;
          });
        }
      }
    });
  };

  const handleSubmitDocuments = async ({ method, data, fileInfo }) => {
    setIsUploading(true);
    
    try {
      let response;
      
      if (method === 'file') {
        response = await notebookAPI.addFiles(notebookUuid, data);
        if (response.success) {
          showNotification(`Додано ${response.uploaded_count} файл(ів). Обробка почалася.`, 'success');
        }
      } else if (method === 'url') {
        response = await notebookAPI.addFromUrl(notebookUuid, data);
        if (response.success) {
          showNotification(`Документ з URL додано. Обробка почалася.`, 'success');
        }
      } else if (method === 'google_doc_url') {
        response = await notebookAPI.addGoogleDoc(notebookUuid, data);
        if (response.success) {
          showNotification(`Google документ додано. Обробка почалася.`, 'success');
        } else if (response.requires_auth) {
          showNotification(`❌ Потрібна автентифікація Google. Будь ласка, підключіть обліковий запис.`, 'error');
        }
      } else if (method === 'google_drive') {
        response = await notebookAPI.addGoogleDrive(notebookUuid, data);
        console.log('Google Drive response:', response);
        if (response.success) {
          showNotification(`Файл з Google Drive додано. Обробка почалася.`, 'success');
        } else if (response.requires_auth) {
          showNotification(`❌ Потрібна автентифікація Google. Будь ласка, підключіть обліковий запис.`, 'error');
        }
      } else if (method === 'clickup') {
        response = await notebookAPI.addClickUp(notebookUuid, data.task_id, data.attachment_id);
        if (response.success) {
          showNotification(`Файл з ClickUp додано. Обробка почалася.`, 'success');
        } else if (response.requires_auth) {
          showNotification(`❌ ClickUp API token не налаштовано. Перейдіть до Settings для налаштування API ключа.`, 'error');
        }
      } else if (method === 'clickup_url') {
        // Extract workspace_id and page_ids from fileInfo if available
        const workspaceId = fileInfo?.workspace_id || null;
        const pageIds = fileInfo?.page_ids || null; // null means all pages
        response = await notebookAPI.addClickUpUrl(notebookUuid, data, null, workspaceId, pageIds);
        if (response.success) {
          showNotification(`Додано ${response.count || 1} файл(ів) з ClickUp. Обробка почалася.`, 'success');
        } else if (response.requires_auth) {
          showNotification(`❌ ClickUp API token не налаштовано. Перейдіть до Settings для налаштування API ключа.`, 'error');
        }
      }
      
      if (response && response.success) {
        console.log('Document added successfully, response:', response);
        showNotification(`Файл додано успішно. Оновлюємо список...`, 'success');
        
        // Start polling to refresh document list
        setIsPolling(true);
        
        // Small delay to ensure document is created in database
        await new Promise(resolve => setTimeout(resolve, 500));
        
        // Reload notebook data
        await loadNotebook();
        // Note: documents.length here might show old value due to React state updates
        // The actual update will happen in the next render
        handleCloseModal();
      } else if (response) {
        showNotification(`❌ Помилка: ${response.error}`, 'error');
        // Don't close modal on error, let user try again
      } else {
        showNotification(`❌ Помилка: не вдалося додати документ`, 'error');
      }
    } catch (error) {
      console.error('Error in handleSubmitDocuments:', error);
      showNotification(`❌ Помилка завантаження: ${error.message}`, 'error');
    } finally {
      setIsUploading(false);
    }
  };

  const handleSendMessage = async (e) => {
    e.preventDefault();
    
    if (!inputText.trim() || isQuerying) return;

    if (!notebook?.corpus_name) {
      showNotification('Блокнот ще не готовий для чату', 'error');
      return;
    }

    const userMessage = inputText.trim();
    setInputText('');
    
    // Prepare conversation history BEFORE adding current message
    // This ensures the current message is not included in history
    const conversationHistory = messages
      .filter(msg => msg.type === 'user' || msg.type === 'assistant')
      .slice(-10); // Keep last 10 messages to avoid token limit
    
    // Add user message to UI
    setMessages(prev => [...prev, { type: 'user', text: userMessage }]);
    setIsQuerying(true);

    // Add loading indicator
    const loadingId = Date.now() + 1;
    setMessages(prev => [...prev, { id: loadingId, type: 'loading' }]);

    try {
      // Get notebook settings
      let settings = null;
      if (notebook.settings) {
        try {
          settings = typeof notebook.settings === 'string' 
            ? JSON.parse(notebook.settings) 
            : notebook.settings;
        } catch (e) {
          console.error('Error parsing notebook settings:', e);
        }
      }
      
      const response = await corporaAPI.query(
        notebook.corpus_name, 
        userMessage, 
        conversationHistory,
        settings?.top_k || 10,
        settings?.use_custom_prompt ? settings.custom_system_prompt : null,
        settings
      );
      
      // Remove loading indicator
      setMessages(prev => prev.filter(msg => msg.id !== loadingId));
      
      if (response.success && response.contexts && response.contexts.length > 0) {
        const answer = response.contexts[0].text;
        const sources = response.sources || []; // Get sources from response
        
        // Debug logging
        console.log('Response received:', response);
        console.log('Sources:', sources);
        console.log('Sources count:', sources.length);
        
        setMessages(prev => [...prev, { 
          type: 'assistant', 
          text: answer,
          sources: sources
        }]);
      } else {
        setMessages(prev => [...prev, { 
          type: 'assistant', 
          text: response.error || 'Не вдалося знайти відповідь',
          sources: []
        }]);
      }
    } catch (error) {
      // Remove loading indicator
      setMessages(prev => prev.filter(msg => msg.id !== loadingId));
      
      setMessages(prev => [...prev, { 
        type: 'assistant', 
        text: `Помилка: ${error.message}`,
        sources: []
      }]);
    } finally {
      setIsQuerying(false);
    }
  };

  if (isLoading) {
    return (
      <div className="h-screen w-full flex items-center justify-center bg-white">
        <div className="text-center">
          <div className="w-12 h-12 border-4 border-blue-500 border-t-transparent rounded-full animate-spin mx-auto mb-4"></div>
          <p className="text-gray-600">Завантаження блокноту...</p>
        </div>
      </div>
    );
  }

  if (!notebook) {
    return null;
  }

  const completedCount = documents.filter(d => d.status === 'completed' || d.status === 'uploaded').length;
  const processingCount = documents.filter(d => d.status === 'pending' || d.status === 'uploading' || d.status === 'processing').length;
  const failedCount = documents.filter(d => d.status === 'failed').length;

  return (
    <div className="h-screen w-full flex bg-white">
      {/* Sidebar */}
      <div className="w-72 bg-[#F8F8F8] border-r border-gray-200 flex flex-col">
        <div className="p-6 border-b border-gray-200">
          <div className="flex items-center justify-between mb-4">
            <button 
              onClick={() => navigate('/notebooks')}
              className="flex items-center gap-2 text-gray-600 hover:text-gray-900 transition-colors cursor-pointer"
            >
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M15 19l-7-7 7-7" />
              </svg>
              <span className="text-sm">Back</span>
            </button>
            <button
              onClick={() => setShowSettingsModal(true)}
              className="p-1.5 text-gray-600 hover:text-gray-900 hover:bg-gray-100 rounded-md transition-colors cursor-pointer"
              title="Налаштування"
            >
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" />
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
              </svg>
            </button>
          </div>
          <h1 className="text-base font-normal text-gray-900">{notebook.name}</h1>
          {notebook.description && <p className="text-xs text-gray-600 mt-1 font-normal">{notebook.description}</p>}
        </div>

        {/* Documents List in Sidebar */}
        <div className="flex-1 overflow-y-auto p-4">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-medium text-gray-900">Documents</h2>
            <button 
              onClick={handleAddFiles}
              disabled={isUploading}
              className="text-xs text-gray-600 hover:text-gray-900 transition-colors disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
            >
              {isUploading ? 'Uploading...' : '+ Add'}
            </button>
          </div>
          <div className="flex gap-2 mb-4 text-xs text-gray-600">
            <span>{completedCount} completed</span>
            {processingCount > 0 && <span>• {processingCount} processing</span>}
            {failedCount > 0 && <span className="text-red-600">• {failedCount} failed</span>}
          </div>
          {isPolling && (
            <div className="flex items-center gap-2 text-xs text-gray-500 mb-4">
              <div className="w-3 h-3 border border-gray-400 border-t-transparent rounded-full animate-spin"></div>
              <span>Updating...</span>
            </div>
          )}
          
          {documents.length === 0 ? (
            <div className="text-center py-12 text-gray-500 text-sm">
              No documents
            </div>
          ) : (
            <div className="space-y-2">
              {documents.map((doc) => (
                <div 
                  key={doc.id} 
                  className="p-3 border border-gray-200 rounded-lg hover:border-gray-300 transition-colors bg-white relative group"
                >
                  <div className="flex items-start gap-2">
                    <div className="text-base flex-shrink-0 mt-0.5">
                      {doc.source_url && doc.source_url.includes('clickup.com') ? (
                        <img 
                          src="https://clickup.com/images/for-se-page/clickup.png" 
                          alt="ClickUp" 
                          className="w-4 h-4"
                        />
                      ) : (
                        getFileIcon(doc)
                      )}
                    </div>
                    <div className="flex-1 min-w-0">
                      <div 
                        className="text-xs font-normal text-gray-900 truncate" 
                        title={doc.source_url ? `${doc.filename}${doc.source_url.includes('clickup.com') ? `\n${doc.source_url}` : ''}` : doc.filename}
                      >
                        {getDisplayName(doc)}
                      </div>
                      <div className="flex items-center gap-2 mt-1 text-xs text-gray-500">
                        <span>{formatFileSize(doc.file_size)}</span>
                        <span>•</span>
                        <span>{getStatusText(doc.status)}</span>
                      </div>
                    </div>
                  </div>
                  <button
                    onClick={(e) => handleDeleteDocument(e, doc.id, getDisplayName(doc))}
                    disabled={deletingDocs[doc.id]}
                    className={`absolute top-2 right-2 p-1.5 rounded-md hover:bg-gray-100 transition-colors ${
                      deletingDocs[doc.id] 
                        ? 'opacity-50 cursor-not-allowed' 
                        : 'opacity-0 group-hover:opacity-100 cursor-pointer'
                    }`}
                    title="Видалити документ"
                    type="button"
                  >
                    {deletingDocs[doc.id] ? (
                      <div className="w-3 h-3 border border-gray-400 border-t-transparent rounded-full animate-spin"></div>
                    ) : (
                      <svg 
                        width="14" 
                        height="14" 
                        viewBox="0 0 24 24" 
                        fill="none" 
                        stroke="currentColor" 
                        strokeWidth="2" 
                        strokeLinecap="round" 
                        strokeLinejoin="round"
                        className="text-gray-400 hover:text-gray-600"
                      >
                        <path d="M3 6h18"></path>
                        <path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"></path>
                        <path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"></path>
                        <line x1="10" y1="11" x2="10" y2="17"></line>
                        <line x1="14" y1="11" x2="14" y2="17"></line>
                      </svg>
                    )}
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Main Content */}
      <div className="flex-1 flex flex-col overflow-hidden bg-white">
        <>
          <div className="flex-1 overflow-y-auto">
            <div className="max-w-3xl mx-auto px-8 py-12">
              {messages.length === 0 ? (
                <div className="flex flex-col items-center justify-center h-full text-center">
                  <h3 className="text-4xl font-normal text-gray-900 mb-4 tracking-tight">Ready to chat</h3>
                  <p className="text-base text-gray-600 mb-12 font-normal">Ask questions about your knowledge base</p>
                      <div className="flex gap-4">
                        <button 
                          onClick={() => setInputText('What information is available in this knowledge base?')}
                          className="px-6 py-3 text-sm font-normal text-gray-900 border border-gray-200 hover:border-gray-300 rounded-lg transition-colors bg-white cursor-pointer"
                        >
                          What information is available?
                        </button>
                        <button 
                          onClick={() => setInputText('What are the main topics and concepts covered?')}
                          className="px-6 py-3 text-sm font-normal text-gray-900 border border-gray-200 hover:border-gray-300 rounded-lg transition-colors bg-white cursor-pointer"
                        >
                          What are the main topics?
                        </button>
                      </div>
                    </div>
                  ) : (
                    <div className="space-y-8 pb-12">
                      {messages.map((msg, index) => {
                        // Handle loading message
                        if (msg.type === 'loading') {
                          return (
                            <div key={msg.id || index} className="flex gap-4">
                              <div className="w-8 h-8 rounded-full bg-gray-100 flex items-center justify-center flex-shrink-0 mt-1">
                                <div className="w-4 h-4 border-2 border-gray-400 border-t-transparent rounded-full animate-spin"></div>
                              </div>
                              <div className="flex-1">
                                <div className="bg-gray-50 rounded-lg px-4 py-3">
                                  <div className="text-sm text-gray-500">Thinking...</div>
                                </div>
                              </div>
                            </div>
                          );
                        }

                        return (
                          <div 
                            key={msg.id || index} 
                            className={`flex gap-4 ${
                              msg.type === 'user' ? 'justify-end' : 'justify-start'
                            }`}
                          >
                            {msg.type === 'assistant' && (
                              <div className="w-8 h-8 rounded-full bg-gray-100 flex items-center justify-center flex-shrink-0 mt-1">
                                <svg className="w-4 h-4 text-gray-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M9.813 15.904L9 18.75l-.813-2.846a4.5 4.5 0 00-3.09-3.09L2.25 12l2.846-.813a4.5 4.5 0 003.09-3.09L9 5.25l.813 2.846a4.5 4.5 0 003.09 3.09L15.75 12l-2.846.813a4.5 4.5 0 00-3.09 3.09zM18.259 8.715L18 9.75l-.259-1.035a3.375 3.375 0 00-2.455-2.456L14.25 6l1.036-.259a3.375 3.375 0 002.455-2.456L18 2.25l.259 1.035a3.375 3.375 0 002.456 2.456L21.75 6l-1.035.259a3.375 3.375 0 00-2.456 2.456zM16.894 20.567L16.5 21.75l-.394-1.183a2.25 2.25 0 00-1.423-1.423L13.5 18.75l1.183-.394a2.25 2.25 0 001.423-1.423l.394-1.183.394 1.183a2.25 2.25 0 001.423 1.423l1.183.394-1.183.394a2.25 2.25 0 00-1.423 1.423z" />
                                </svg>
                              </div>
                            )}
                            <div 
                              className={`max-w-[85%] ${
                                msg.type === 'user'
                                  ? 'bg-gray-900 text-white'
                                  : 'bg-gray-50 text-gray-900'
                              } rounded-lg px-4 py-3`}
                            >
                              {msg.type === 'assistant' ? (
                                <>
                                  <div className="text-sm text-gray-900">
                                    <ReactMarkdown
                                      components={{
                                        p: ({node, ...props}) => <p className="mb-4 last:mb-0 text-gray-900 leading-relaxed" {...props} />,
                                        ul: ({node, ...props}) => <ul className="list-disc pl-6 mb-4 space-y-2 text-gray-900" {...props} />,
                                        ol: ({node, ...props}) => <ol className="list-decimal pl-6 mb-4 space-y-2 text-gray-900" {...props} />,
                                        li: ({node, ...props}) => <li className="text-gray-900 leading-relaxed" {...props} />,
                                        strong: ({node, ...props}) => <strong className="font-semibold text-gray-900" {...props} />,
                                        em: ({node, ...props}) => <em className="italic text-gray-900" {...props} />,
                                        code: ({node, className, children, ...props}) => {
                                          const isInline = !className;
                                          return isInline ? (
                                            <code className="bg-gray-200 px-1.5 py-0.5 rounded text-xs font-mono text-gray-900" {...props}>
                                              {children}
                                            </code>
                                          ) : (
                                            <code className={className} {...props}>
                                              {children}
                                            </code>
                                          );
                                        },
                                        pre: ({node, ...props}) => <pre className="bg-gray-100 p-3 rounded overflow-x-auto mb-4 text-gray-900 text-xs font-mono" {...props} />,
                                        h1: ({node, ...props}) => <h1 className="text-lg font-semibold mb-3 mt-6 first:mt-0 text-gray-900" {...props} />,
                                        h2: ({node, ...props}) => <h2 className="text-base font-semibold mb-2 mt-5 first:mt-0 text-gray-900" {...props} />,
                                        h3: ({node, ...props}) => <h3 className="text-sm font-semibold mb-2 mt-4 first:mt-0 text-gray-900" {...props} />,
                                        h4: ({node, ...props}) => <h4 className="text-sm font-semibold mb-2 mt-3 first:mt-0 text-gray-900" {...props} />,
                                        blockquote: ({node, ...props}) => <blockquote className="border-l-4 border-gray-300 pl-4 italic my-4 text-gray-700" {...props} />,
                                        hr: ({node, ...props}) => <hr className="my-4 border-gray-200" {...props} />,
                                        a: ({node, ...props}) => <a className="text-blue-600 hover:text-blue-800 underline" target="_blank" rel="noopener noreferrer" {...props} />,
                                      }}
                                    >
                                      {msg.text}
                                    </ReactMarkdown>
                                  </div>
                                  {/* Display sources if available */}
                                  {msg.sources && Array.isArray(msg.sources) && msg.sources.length > 0 && (
                                    <div className="mt-4 pt-3 border-t border-gray-200">
                                      <div className="text-xs font-medium text-gray-500 mb-2">Джерела:</div>
                                      <div className="flex flex-wrap gap-2">
                                        {msg.sources.map((source, idx) => {
                                          // Handle different source formats
                                          const sourceUri = source?.uri || source?.source || source;
                                          const displayName = source?.display_name || sourceUri || 'Unknown source';
                                          
                                          return (
                                            <div 
                                              key={idx}
                                              className="inline-flex items-center gap-1 px-2 py-1 bg-gray-100 rounded text-xs text-gray-700"
                                              title={sourceUri}
                                            >
                                              <svg className="w-3 h-3 text-gray-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
                                              </svg>
                                              <span className="truncate max-w-[200px]">{displayName}</span>
                                            </div>
                                          );
                                        })}
                                      </div>
                                    </div>
                                  )}
                                </>
                              ) : (
                                <div className="text-sm leading-relaxed whitespace-pre-wrap text-white">{msg.text}</div>
                              )}
                            </div>
                            {msg.type === 'user' && (
                              <div className="w-8 h-8 rounded-full bg-gray-100 flex items-center justify-center flex-shrink-0 mt-1">
                                <svg className="w-4 h-4 text-gray-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M15.75 6a3.75 3.75 0 11-7.5 0 3.75 3.75 0 017.5 0zM4.501 20.118a7.5 7.5 0 0114.998 0A17.933 17.933 0 0112 21.75c-2.676 0-5.216-.584-7.499-1.632z" />
                                </svg>
                              </div>
                            )}
                          </div>
                        );
                      })}
                      <div ref={messagesEndRef} />
                    </div>
                  )}
                </div>
              </div>

              <div className="border-t border-gray-100 bg-white">
                {processingCount > 0 && (
                  <div className="max-w-3xl mx-auto px-8 pt-4">
                    <div className="bg-yellow-50 border border-yellow-200 rounded-lg px-4 py-3 flex items-start gap-3">
                      <svg className="w-5 h-5 text-yellow-600 flex-shrink-0 mt-0.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
                      </svg>
                      <div className="flex-1">
                        <p className="text-sm text-yellow-800 font-medium">
                          Увага: {processingCount} файл(ів) ще обробляється
                        </p>
                        <p className="text-xs text-yellow-700 mt-1">
                          Відповідь може бути неточна, оскільки деякі документи ще не оброблені
                        </p>
                      </div>
                    </div>
                  </div>
                )}
                <form onSubmit={handleSendMessage} className="max-w-3xl mx-auto px-8 py-6">
                  <div className="flex gap-3">
                    <input
                      type="text"
                      value={inputText}
                      onChange={(e) => setInputText(e.target.value)}
                      placeholder="Ask a question..."
                      disabled={isQuerying}
                      className="flex-1 px-4 py-3 border border-gray-200 rounded-lg focus:outline-none focus:border-gray-400 disabled:bg-gray-50 text-sm"
                    />
                    <button 
                      type="submit" 
                      disabled={isQuerying || !inputText.trim()}
                      className="px-6 py-3 bg-gray-900 text-white rounded-lg hover:bg-gray-800 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer transition-colors text-sm font-normal"
                    >
                      Send
                    </button>
                  </div>
                </form>
              </div>
        </>
      </div>

      {/* Add Documents Modal */}
      <AddDocumentsModal
        isOpen={showAddModal}
        onClose={handleCloseModal}
        onSubmit={handleSubmitDocuments}
        isSubmitting={isUploading}
      />

      {/* Settings Modal */}
      <SettingsModal
        isOpen={showSettingsModal}
        onClose={() => setShowSettingsModal(false)}
        notebook={notebook}
        onUpdate={async (data) => {
          const response = await notebookAPI.update(notebookUuid, data);
          if (response.success) {
            // Reload notebook data
            await loadNotebook();
          } else {
            throw new Error(response.error || 'Failed to update notebook');
          }
        }}
      />
      
      {/* Confirm Dialog */}
      <ConfirmDialog
        isOpen={confirmDialog.isOpen}
        onClose={() => setConfirmDialog({ isOpen: false, title: '', message: '', onConfirm: null })}
        onConfirm={confirmDialog.onConfirm || (() => {})}
        title={confirmDialog.title}
        message={confirmDialog.message}
        confirmText="Видалити"
        cancelText="Скасувати"
        variant="danger"
      />
    </div>
  );
};

export default NotebookPage;

