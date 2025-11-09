import { useState, useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { useApp } from '../contexts/AppContext';
import { corporaAPI, ragAPI } from '../services/api';
import ConfirmDialog from './ConfirmDialog';

const ChatTab = () => {
  const navigate = useNavigate();
  const { showNotification, switchTab } = useApp();
  const [corpora, setCorpora] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [deleting, setDeleting] = useState({});
  const hasLoadedRef = useRef(false);
  
  // Confirm dialog state
  const [confirmDialog, setConfirmDialog] = useState({
    isOpen: false,
    title: '',
    message: '',
    onConfirm: null
  });

  useEffect(() => {
    // Prevent double call in StrictMode
    if (hasLoadedRef.current) return;
    hasLoadedRef.current = true;
    loadCorpora();
  }, []);

  // Check for newly created notebook - redirect to notebook page
  useEffect(() => {
    const newNotebookUuid = localStorage.getItem('newNotebookUuid');
    
    if (newNotebookUuid) {
      // Clear localStorage and navigate to notebook page
      localStorage.removeItem('newNotebookUuid');
      localStorage.removeItem('newNotebookName');
      navigate(`/notebooks/${newNotebookUuid}`);
    }
  }, [navigate]);

  const loadCorpora = async () => {
    try {
      setLoading(true);
      const response = await corporaAPI.list();
      
      if (response.success && response.corpora && response.corpora.length > 0) {
        setCorpora(response.corpora);
        setError(null);
      } else {
        // No notebooks found - this is normal, not an error
        setCorpora([]);
        setError(null);
      }
    } catch (err) {
      setError(`Помилка завантаження блокнотів: ${err.message}`);
    } finally {
      setLoading(false);
    }
  };

  const handleNotebookClick = (notebookUuid) => {
    navigate(`/notebooks/${notebookUuid}`);
  };

  const handleDeleteNotebook = async (e, notebookUuid, notebookName) => {
    e.stopPropagation();
    
    setConfirmDialog({
      isOpen: true,
      title: 'Видалити блокнот?',
      message: `Ви впевнені, що хочете видалити блокнот "${notebookName}"? Ця дія незворотна.`,
      onConfirm: async () => {
        setDeleting(prev => ({ ...prev, [notebookUuid]: true }));
        try {
          const response = await ragAPI.delete(notebookUuid);
          if (response.success) {
            showNotification(`Блокнот "${notebookName}" успішно видалено!`, 'success');
            // Reload list
            loadCorpora();
          } else {
            showNotification(`❌ Помилка видалення: ${response.error}`, 'error');
          }
        } catch (err) {
          showNotification(`❌ Помилка з'єднання: ${err.message}`, 'error');
        } finally {
          setDeleting(prev => {
            const newState = { ...prev };
            delete newState[notebookUuid];
            return newState;
          });
        }
      }
    });
  };

  return (
    <div className="h-full flex flex-col bg-white">
      {/* Header */}
      <div className="border-b border-gray-200 px-8 py-4">
        <h2 className="text-2xl font-normal text-gray-900">Select a notebook</h2>
        <p className="text-sm text-gray-600 mt-1">Choose a notebook to start chatting</p>
      </div>

      {/* Notebook Cards */}
      <div className="flex-1 overflow-y-auto px-8 py-12">
        {loading ? (
          <div className="max-w-6xl mx-auto">
            <div className="flex items-center justify-center py-12">
              <div className="w-8 h-8 border-2 border-gray-400 border-t-transparent rounded-full animate-spin"></div>
              <span className="ml-3 text-sm text-gray-600">Завантаження блокнотів...</span>
            </div>
          </div>
        ) : error ? (
          <div className="max-w-6xl mx-auto">
            <div className="text-center py-12">
              <div className="text-sm text-red-600">{error}</div>
            </div>
          </div>
        ) : corpora.length === 0 ? (
          <div className="h-full flex items-center justify-center">
            <div className="text-center">
              <h3 className="text-4xl font-normal text-gray-900 mb-4 tracking-tight">Begin</h3>
              <p className="text-base text-gray-600 font-normal">
                Create your first notebook to{' '}
                <button
                  onClick={() => switchTab('create-notebook')}
                  className="text-gray-900 underline hover:text-gray-700 transition-colors cursor-pointer"
                >
                  get started
                </button>
              </p>
            </div>
          </div>
        ) : (
          <div className="max-w-6xl mx-auto">
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
              {corpora.map(corpus => (
                <div
                  key={corpus.uuid}
                  className="relative p-6 border border-gray-200 rounded-lg hover:border-gray-300 hover:shadow-sm transition-all bg-white cursor-pointer"
                >
                  <button
                    onClick={() => handleNotebookClick(corpus.uuid)}
                    className="w-full text-left cursor-pointer"
                  >
                    <div className="flex items-start gap-4">
                      <div className="w-12 h-12 rounded-lg bg-gray-100 flex items-center justify-center flex-shrink-0">
                        <svg className="w-6 h-6 text-gray-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M19 11H5m14 0a2 2 0 012 2v6a2 2 0 01-2 2H5a2 2 0 01-2-2v-6a2 2 0 012-2m14 0V9a2 2 0 00-2-2M5 11V9a2 2 0 012-2m0 0V5a2 2 0 012-2h6a2 2 0 012 2v2M7 7h10" />
                        </svg>
                      </div>
                      <div className="flex-1 min-w-0">
                        <h3 className="text-base font-normal text-gray-900 mb-1 truncate">
                          {corpus.display_name}
                        </h3>
                        {corpus.description && corpus.description !== 'No description' && (
                          <p className="text-sm text-gray-600 line-clamp-2">
                            {corpus.description}
                          </p>
                        )}
                      </div>
                      <svg className="w-5 h-5 text-gray-400 flex-shrink-0 mt-1" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M9 5l7 7-7 7" />
                      </svg>
                    </div>
                  </button>
                  <button
                    onClick={(e) => handleDeleteNotebook(e, corpus.uuid, corpus.display_name)}
                    disabled={deleting[corpus.uuid]}
                    className={`absolute bottom-3 right-3 p-2 rounded-md transition-colors ${
                      deleting[corpus.uuid] 
                        ? 'opacity-50 cursor-not-allowed' 
                        : 'hover:bg-gray-100 cursor-pointer'
                    }`}
                    title="Видалити блокнот"
                    type="button"
                  >
                    {deleting[corpus.uuid] ? (
                      <div className="w-4 h-4 border-2 border-gray-400 border-t-transparent rounded-full animate-spin"></div>
                    ) : (
                      <svg 
                        width="16" 
                        height="16" 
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
          </div>
        )}
      </div>
      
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


export default ChatTab;

