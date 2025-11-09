import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useApp } from '../contexts/AppContext';
import { notebookAPI } from '../services/api';
import AddDocumentsModal from './AddDocumentsModal';

const CreateNotebookTab = () => {
  const navigate = useNavigate();
  const { showNotification } = useApp();
  
  // Step management
  const [currentStep, setCurrentStep] = useState(1);
  const totalSteps = 3;
  
  // Step 1: Basic Information
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  
  // Step 2: Documents
  const [documents, setDocuments] = useState([]);
  const [showAddModal, setShowAddModal] = useState(false);
  const [expandedDocs, setExpandedDocs] = useState(new Set()); // Track expanded ClickUp docs
  
  // Step 3: Settings (optional)
  const [showAdvancedSettings, setShowAdvancedSettings] = useState(false);
  const [topK, setTopK] = useState(10);
  const [temperature, setTemperature] = useState(0.4);
  const [enableReranking, setEnableReranking] = useState(true);
  const [customSystemPrompt, setCustomSystemPrompt] = useState('');
  const [useCustomPrompt, setUseCustomPrompt] = useState(false);
  
  const [isCreating, setIsCreating] = useState(false);
  const [progress, setProgress] = useState({
    show: false,
    step: 'rag',
    percentage: 0,
    text: 'Підготовка...',
  });

  const handleAddDocuments = async ({ method, data, fileInfo }) => {
    if (method === 'file') {
      const newDocs = data.map(file => ({
        type: 'file',
        data: file,
        name: file.name,
        size: file.size
      }));
      setDocuments(prev => [...prev, ...newDocs]);
    } else if (method === 'url') {
      setDocuments(prev => [...prev, {
        type: 'url',
        data: data,
        name: data.length > 50 ? data.substring(0, 47) + '...' : data,
        fullName: data
      }]);
    } else if (method === 'google_drive') {
      const fileName = fileInfo?.name || `Google Drive File (${data.substring(0, 8)}...)`;
      setDocuments(prev => [...prev, {
        type: 'google_drive',
        data: data,
        name: fileName,
        fullName: fileInfo?.name ? `Google Drive: ${fileInfo.name}` : `Google Drive: ${data}`
      }]);
    } else if (method === 'google_doc_url') {
      setDocuments(prev => [...prev, {
        type: 'google_doc_url',
        data: data,
        name: data.length > 50 ? data.substring(0, 47) + '...' : data,
        fullName: data
      }]);
    } else if (method === 'clickup') {
      const fileName = fileInfo?.name || fileInfo?.full_name || `ClickUp File (${data.task_id.substring(0, 8)}...)`;
      setDocuments(prev => [...prev, {
        type: 'clickup',
        data: data,
        name: fileName,
        fullName: fileInfo?.full_name || `ClickUp: ${fileName}`
      }]);
    } else if (method === 'clickup_url') {
      // For ClickUp docs, show document name and list of selected pages
      const docName = fileInfo?.name || fileInfo?.full_name || 'ClickUp Document';
      const pages = fileInfo?.pages || [];
      const pageCount = pages.length;
      
      setDocuments(prev => [...prev, {
        type: 'clickup_url',
        data: data,
        name: docName,
        fullName: docName,
        info: fileInfo || {},
        clickupDoc: {
          name: docName,
          pages: pages,
          pageCount: pageCount,
          allPages: fileInfo?.page_ids === null // null means all pages selected
        }
      }]);
    }
    setShowAddModal(false);
  };

  const handleRemoveDocument = (index) => {
    setDocuments(documents.filter((_, i) => i !== index));
    // Update expanded docs set after removal
    const newExpanded = new Set();
    expandedDocs.forEach(expandedIndex => {
      if (expandedIndex < index) {
        newExpanded.add(expandedIndex);
      } else if (expandedIndex > index) {
        newExpanded.add(expandedIndex - 1);
      }
    });
    setExpandedDocs(newExpanded);
  };

  const getDocIcon = (doc) => {
    if (doc.type === 'url') return '🔗';
    if (doc.type === 'google_drive') return '📁';
    if (doc.type === 'google_doc_url') return '📄';
    if (doc.type === 'clickup') return '📎';
    if (doc.type === 'clickup_url') return '📎';
    
    const ext = doc.name.split('.').pop().toLowerCase();
    const icons = {
      'pdf': '📕',
      'txt': '📄',
      'md': '📝',
      'doc': '📘',
      'docx': '📘'
    };
    return icons[ext] || '📄';
  };

  const formatFileSize = (bytes) => {
    if (!bytes) return '';
    if (bytes === 0) return '0 Bytes';
    const k = 1024;
    const sizes = ['Bytes', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return Math.round(bytes / Math.pow(k, i) * 100) / 100 + ' ' + sizes[i];
  };

  const canGoToNextStep = () => {
    if (currentStep === 1) {
      return name.trim().length > 0;
    }
    if (currentStep === 2) {
      return documents.length > 0;
    }
    return true;
  };

  const handleNext = () => {
    if (currentStep < totalSteps && canGoToNextStep()) {
      setCurrentStep(currentStep + 1);
    }
  };

  const handlePrevious = () => {
    if (currentStep > 1) {
      setCurrentStep(currentStep - 1);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();

    if (!name.trim()) {
      showNotification('Будь ласка, вкажіть назву блокноту', 'error');
      setCurrentStep(1);
      return;
    }

    if (documents.length === 0) {
      showNotification('Будь ласка, додайте хоча б один документ', 'error');
      setCurrentStep(2);
      return;
    }

    setIsCreating(true);
    setProgress({
      show: true,
      step: 'rag',
      percentage: 50,
      text: 'Створення блокноту...',
    });

    try {
      // Prepare settings if advanced settings are enabled
      let settings = null;
      if (showAdvancedSettings) {
        settings = {
          top_k: topK,
          temperature: temperature,
          enable_reranking: enableReranking,
          custom_system_prompt: useCustomPrompt ? customSystemPrompt : null,
          use_custom_prompt: useCustomPrompt,
        };
      }

      const response = await notebookAPI.createWithDocuments(name, description, documents, settings);

      if (response.success) {
        setProgress({
          show: true,
          step: 'rag',
          percentage: 100,
          text: '✅ Блокнот створено! Документи обробляються...',
        });

        await new Promise(resolve => setTimeout(resolve, 800));

        showNotification(`Блокнот "${name}" створено з ${documents.length} документ(ами). Обробка у фоні.`, 'success');

        setTimeout(() => {
          navigate(`/notebooks/${response.notebook_uuid}`);
        }, 1000);
      } else {
        if (response.validation_error) {
          setProgress({ show: false, step: 'rag', percentage: 0, text: 'Підготовка...' });
          showNotification(response.error || 'Блокнот з такою назвою вже існує', 'error');
          setCurrentStep(1);
          return;
        }
        throw new Error(response.error || 'Невідома помилка');
      }
    } catch (err) {
      setProgress({
        show: true,
        step: 'rag',
        percentage: 0,
        text: '❌ Помилка створення блокноту',
      });
      showNotification(`❌ Помилка: ${err.message}`, 'error');

      setTimeout(() => {
        setProgress({ show: false, step: 'rag', percentage: 0, text: 'Підготовка...' });
      }, 3000);
    } finally {
      setIsCreating(false);
    }
  };

  if (progress.show) {
    return (
      <div className="w-full h-full overflow-y-auto bg-white">
        <div className="max-w-2xl mx-auto px-8 py-12">
          <div className="space-y-6 mb-8">
            <div className="flex items-center gap-4 p-4 border border-gray-100 rounded-lg">
              <span className="text-sm font-normal text-gray-900">Створення блокноту...</span>
            </div>
            <div className="flex items-center gap-4 p-4 border border-gray-100 rounded-lg">
              <span className="text-sm font-normal text-gray-600">Завантаження файлів...</span>
            </div>
            <div className="flex items-center gap-4 p-4 border border-gray-100 rounded-lg">
              <span className="text-sm font-normal text-gray-600">Імпорт до блокноту...</span>
            </div>
          </div>
          <div className="w-full bg-gray-100 rounded-full h-1 mb-4">
            <div 
              className="bg-gray-900 h-1 rounded-full transition-all duration-300"
              style={{ width: `${progress.percentage}%` }}
            ></div>
          </div>
          <p className="text-center text-sm text-gray-600">{progress.text}</p>
        </div>
      </div>
    );
  }

  return (
    <div className="w-full h-full overflow-y-auto bg-white">
      <div className="max-w-4xl mx-auto px-8 py-12">
        {/* Header */}
        <div className="mb-12">
          <h2 className="text-4xl font-normal text-gray-900 mb-3 tracking-tight">Створити новий блокнот</h2>
          <p className="text-base text-gray-600 font-normal">Створіть базу знань з ваших документів за кілька кроків</p>
        </div>

        {/* Step Indicator */}
        <div className="mb-12">
          <div className="flex items-center justify-between mb-4">
            {[1, 2, 3].map((step) => (
              <div key={step} className="flex items-center flex-1">
                <div className="flex flex-col items-center flex-1">
                  <div
                    className={`w-10 h-10 rounded-full flex items-center justify-center text-sm font-medium transition-colors ${
                      step < currentStep
                        ? 'bg-gray-900 text-white'
                        : step === currentStep
                        ? 'bg-gray-900 text-white'
                        : 'bg-gray-100 text-gray-400'
                    }`}
                  >
                    {step < currentStep ? (
                      <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
                      </svg>
                    ) : (
                      step
                    )}
                  </div>
                  <span
                    className={`mt-2 text-xs font-normal ${
                      step <= currentStep ? 'text-gray-900' : 'text-gray-400'
                    }`}
                  >
                    {step === 1 && 'Основна інформація'}
                    {step === 2 && 'Документи'}
                    {step === 3 && 'Налаштування'}
                  </span>
                </div>
                {step < totalSteps && (
                  <div
                    className={`flex-1 h-0.5 mx-2 ${
                      step < currentStep ? 'bg-gray-900' : 'bg-gray-100'
                    }`}
                  />
                )}
              </div>
            ))}
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-8">
          {/* Step 1: Basic Information */}
          {currentStep === 1 && (
            <div className="space-y-6 animate-fadeIn">
            <div>
                <h3 className="text-xl font-normal text-gray-900 mb-6">Основна інформація</h3>
              
              <div className="space-y-6">
                <div>
                    <label htmlFor="notebook-name" className="block text-sm font-medium text-gray-900 mb-2.5">
                      Назва блокноту <span className="text-red-500">*</span>
                  </label>
                    <div className="relative">
                      <div className="absolute inset-y-0 left-0 pl-4 flex items-center pointer-events-none">
                        <svg className="w-5 h-5 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
                        </svg>
                      </div>
                  <input
                    type="text"
                    id="notebook-name"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    required
                        placeholder="Наприклад: Документація API"
                        className="w-full pl-12 pr-4 py-3.5 bg-white border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-gray-900 focus:border-transparent transition-all duration-200 text-sm shadow-sm hover:shadow-md focus:shadow-lg placeholder:text-gray-400"
                      />
                    </div>
                    <p className="mt-2 text-xs text-gray-500 flex items-center gap-1">
                      <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                      </svg>
                      Назва має бути унікальною
                    </p>
                </div>
                
                <div>
                    <label htmlFor="notebook-description" className="block text-sm font-medium text-gray-900 mb-2.5">
                      Опис
                  </label>
                    <div className="relative">
                      <div className="absolute top-4 left-4 pointer-events-none">
                        <svg className="w-5 h-5 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M4 6h16M4 12h16M4 18h7" />
                        </svg>
                      </div>
                  <textarea
                    id="notebook-description"
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                        rows="4"
                        placeholder="Опишіть, що містить цей блокнот..."
                        className="w-full pl-12 pr-4 py-3.5 bg-white border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-gray-900 focus:border-transparent transition-all duration-200 text-sm shadow-sm hover:shadow-md focus:shadow-lg placeholder:text-gray-400 resize-none"
                      />
                    </div>
                    <p className="mt-2 text-xs text-gray-500">Необов'язкове поле</p>
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* Step 2: Documents */}
          {currentStep === 2 && (
            <div className="space-y-6 animate-fadeIn">
            <div>
                <h3 className="text-xl font-normal text-gray-900 mb-6">Джерела знань</h3>
              
                <div className="mb-6">
              <button 
                type="button"
                onClick={() => setShowAddModal(true)}
                disabled={isCreating}
                    className="w-full px-6 py-12 border-2 border-dashed border-gray-200 rounded-2xl hover:border-gray-300 hover:bg-gray-50 transition-all duration-200 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer group"
                  >
                    <span className="flex flex-col items-center gap-3 text-gray-600 group-hover:text-gray-900 transition-colors">
                      <div className="w-14 h-14 rounded-full bg-gray-100 group-hover:bg-gray-200 flex items-center justify-center transition-colors">
                        <svg className="w-7 h-7" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M12 4v16m8-8H4" />
                        </svg>
                      </div>
                      <span className="text-sm font-medium">Додати документи</span>
                      <span className="text-xs text-gray-500">Файли, URL, Google Drive, ClickUp</span>
                </span>
              </button>
                </div>
              
                {documents.length > 0 ? (
                  <div className="space-y-3">
                    <div className="flex items-center justify-between">
                      <h4 className="text-sm font-medium text-gray-900">
                        Додано документів: {documents.length}
                      </h4>
                      <button
                        type="button"
                        onClick={() => setShowAddModal(true)}
                        className="text-xs text-gray-600 hover:text-gray-900 transition-colors cursor-pointer"
                      >
                        + Додати ще
                      </button>
                    </div>
                    <div className="space-y-2 max-h-96 overflow-y-auto">
                    {documents.map((doc, index) => {
                        const isClickUpDoc = doc.type === 'clickup_url' && doc.clickupDoc;
                        const isExpanded = expandedDocs.has(index);
                        const clickupPages = doc.clickupDoc?.pages || [];
                        const pageCount = doc.clickupDoc?.pageCount || 0;
                        const allPagesSelected = doc.clickupDoc?.allPages || false;
                        
                      return (
                        <div 
                          key={`doc-${index}-${doc.name}`} 
                            className="border border-gray-200 rounded-xl bg-white hover:border-gray-300 hover:shadow-md transition-all duration-200 group"
                        >
                            <div className="flex items-center gap-4 p-4">
                              <div className="w-10 h-10 rounded-lg bg-gray-50 flex items-center justify-center flex-shrink-0 group-hover:bg-gray-100 transition-colors">
                            {(doc.type === 'clickup' || doc.type === 'clickup_url') ? (
                              <img 
                                src="https://clickup.com/images/for-se-page/clickup.png" 
                                alt="ClickUp" 
                                    className="w-5 h-5"
                              />
                            ) : (
                                  <span className="text-lg">{getDocIcon(doc)}</span>
                            )}
                              </div>
                              <div className="flex-1 min-w-0">
                                <div className="flex items-center gap-2">
                          <span 
                                    className="block text-sm font-medium text-gray-900 truncate" 
                            title={doc.fullName || doc.name}
                          >
                            {doc.name}
                          </span>
                                  {isClickUpDoc && (
                                    <span className="text-xs text-gray-500 bg-gray-100 px-2 py-0.5 rounded whitespace-nowrap">
                                      {allPagesSelected 
                                        ? `${pageCount} ${pageCount === 1 ? 'сторінка' : 'сторінок'}`
                                        : `${pageCount} ${pageCount === 1 ? 'сторінка' : 'сторінок'} вибрано`
                                      }
                                    </span>
                                  )}
                                </div>
                                {doc.size && !isClickUpDoc && (
                                  <span className="text-xs text-gray-500">
                              {formatFileSize(doc.size)}
                            </span>
                                )}
                              </div>
                              {isClickUpDoc && pageCount > 0 && (
                                <button
                                  type="button"
                                  onClick={() => {
                                    const newExpanded = new Set(expandedDocs);
                                    if (isExpanded) {
                                      newExpanded.delete(index);
                                    } else {
                                      newExpanded.add(index);
                                    }
                                    setExpandedDocs(newExpanded);
                                  }}
                                  className="w-8 h-8 flex items-center justify-center text-gray-400 hover:text-gray-600 hover:bg-gray-50 rounded-lg transition-all duration-200 flex-shrink-0 cursor-pointer"
                                  title={isExpanded ? "Згорнути" : "Розгорнути список сторінок"}
                                >
                                  <svg 
                                    className={`w-4 h-4 transition-transform duration-200 ${isExpanded ? 'rotate-180' : ''}`}
                                    fill="none" 
                                    stroke="currentColor" 
                                    viewBox="0 0 24 24"
                                  >
                                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
                                  </svg>
                                </button>
                          )}
                          <button
                            type="button"
                            onClick={() => handleRemoveDocument(index)}
                                className="w-8 h-8 flex items-center justify-center text-gray-400 hover:text-red-500 hover:bg-red-50 rounded-lg transition-all duration-200 flex-shrink-0 opacity-0 group-hover:opacity-100 cursor-pointer"
                                title="Видалити"
                          >
                            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                            </svg>
                          </button>
                            </div>
                            
                            {/* Expanded pages list for ClickUp docs */}
                            {isClickUpDoc && isExpanded && clickupPages.length > 0 && (
                              <div className="px-4 pb-4 pt-0 border-t border-gray-100 mt-2">
                                <div className="pt-3 space-y-1.5">
                                  <div className="text-xs font-medium text-gray-500 mb-2">
                                    Вибрані сторінки:
                                  </div>
                                  {clickupPages.map((page, pageIndex) => (
                                    <div 
                                      key={page.id || pageIndex}
                                      className="flex items-center gap-2 px-3 py-1.5 bg-gray-50 rounded-lg text-xs text-gray-700"
                                    >
                                      <svg className="w-3.5 h-3.5 text-gray-400 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
                                      </svg>
                                      <span className="truncate">{page.name || 'Untitled Page'}</span>
                                    </div>
                                  ))}
                                </div>
                              </div>
                            )}
                        </div>
                      );
                    })}
                    </div>
                  </div>
                ) : (
                  <div className="text-center py-8 text-gray-500 text-sm">
                    <p>Документи ще не додані</p>
                    <p className="text-xs mt-1">Натисніть кнопку вище, щоб додати документи</p>
                </div>
              )}
            </div>
            </div>
          )}

          {/* Step 3: Settings */}
          {currentStep === 3 && (
            <div className="space-y-6 animate-fadeIn">
          <div>
                <div className="flex items-center justify-between mb-6">
                  <h3 className="text-xl font-normal text-gray-900">Налаштування</h3>
                  <button
                    type="button"
                    onClick={() => setShowAdvancedSettings(!showAdvancedSettings)}
                    className="px-4 py-2 text-sm font-medium text-gray-700 bg-white border border-gray-200 rounded-lg hover:bg-gray-50 hover:border-gray-300 transition-all duration-200 flex items-center gap-2 cursor-pointer"
                  >
                    {showAdvancedSettings ? (
                      <>
                        <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 15l7-7 7 7" />
                        </svg>
                        Приховати
                      </>
                    ) : (
                      <>
                        <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
                        </svg>
                        Показати розширені
                      </>
                    )}
                  </button>
                </div>

                {showAdvancedSettings ? (
                  <div className="space-y-6 p-6 border border-gray-200 rounded-2xl bg-gradient-to-br from-gray-50 to-white shadow-sm">
                    <div>
                      <label htmlFor="top-k" className="block text-sm font-medium text-gray-900 mb-2.5">
                        Кількість документів для пошуку (top_k)
                      </label>
                      <div className="relative">
                        <div className="absolute inset-y-0 left-0 pl-4 flex items-center pointer-events-none">
                          <svg className="w-5 h-5 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
                          </svg>
                        </div>
                        <input
                          type="number"
                          id="top-k"
                          min="1"
                          max="50"
                          value={topK}
                          onChange={(e) => setTopK(parseInt(e.target.value) || 10)}
                          className="w-full pl-12 pr-4 py-3 bg-white border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-gray-900 focus:border-transparent transition-all duration-200 text-sm shadow-sm hover:shadow-md focus:shadow-lg"
                        />
                      </div>
                      <p className="mt-2 text-xs text-gray-500">
                        Скільки документів використовувати для формування відповіді (1-50)
                      </p>
                    </div>

                    <div>
                      <label htmlFor="temperature" className="block text-sm font-medium text-gray-900 mb-2.5">
                        Температура (Temperature)
                      </label>
                      <div className="relative">
                        <div className="absolute inset-y-0 left-0 pl-4 flex items-center pointer-events-none">
                          <svg className="w-5 h-5 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M9.663 17h4.673M12 3v1m6.364 1.636l-.707.707M21 12h-1M4 12H3m3.343-5.657l-.707-.707m2.828 9.9a5 5 0 117.072 0l-.548.547A3.374 3.374 0 0014 18.469V19a2 2 0 11-4 0v-.531c0-.895-.356-1.754-.988-2.386l-.548-.547z" />
                          </svg>
                        </div>
                        <input
                          type="number"
                          id="temperature"
                          min="0"
                          max="2"
                          step="0.1"
                          value={temperature}
                          onChange={(e) => setTemperature(parseFloat(e.target.value) || 0.4)}
                          className="w-full pl-12 pr-4 py-3 bg-white border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-gray-900 focus:border-transparent transition-all duration-200 text-sm shadow-sm hover:shadow-md focus:shadow-lg"
                        />
                      </div>
                      <p className="mt-2 text-xs text-gray-500">
                        Контролює випадковість відповідей (0 = детерміновано, 2 = дуже креативно)
                      </p>
                    </div>

                    <div className="flex items-start gap-3 p-4 bg-white border border-gray-200 rounded-xl hover:border-gray-300 transition-colors cursor-pointer group">
                      <input
                        type="checkbox"
                        id="enable-reranking"
                        checked={enableReranking}
                        onChange={(e) => setEnableReranking(e.target.checked)}
                        className="mt-0.5 w-5 h-5 text-gray-900 border-2 border-gray-300 rounded-md focus:ring-2 focus:ring-gray-900 focus:ring-offset-0 cursor-pointer transition-colors"
                      />
                      <label htmlFor="enable-reranking" className="flex-1 text-sm font-medium text-gray-900 cursor-pointer group-hover:text-gray-700">
                        Увімкнути переранжування результатів
                      </label>
                    </div>
                    <p className="text-xs text-gray-500 ml-7">
                      Переранжування покращує релевантність знайдених документів
                    </p>

                    <div className="pt-4 border-t border-gray-200">
                      <div className="flex items-start gap-3 p-4 bg-white border border-gray-200 rounded-xl hover:border-gray-300 transition-colors cursor-pointer group mb-4">
                        <input
                          type="checkbox"
                          id="use-custom-prompt"
                          checked={useCustomPrompt}
                          onChange={(e) => setUseCustomPrompt(e.target.checked)}
                          className="mt-0.5 w-5 h-5 text-gray-900 border-2 border-gray-300 rounded-md focus:ring-2 focus:ring-gray-900 focus:ring-offset-0 cursor-pointer transition-colors"
                        />
                        <label htmlFor="use-custom-prompt" className="flex-1 text-sm font-medium text-gray-900 cursor-pointer group-hover:text-gray-700">
                          Використовувати власний системний промпт
                        </label>
                      </div>

                      {useCustomPrompt && (
                        <div className="animate-fadeIn">
                          <label htmlFor="custom-prompt" className="block text-sm font-medium text-gray-900 mb-2.5">
                            Власний системний промпт
                          </label>
                          <div className="relative">
                            <div className="absolute top-4 left-4 pointer-events-none">
                              <svg className="w-5 h-5 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M8 10h.01M12 10h.01M16 10h.01M9 16H5a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v8a2 2 0 01-2 2h-5l-5 5v-5z" />
                              </svg>
                            </div>
                            <textarea
                              id="custom-prompt"
                              value={customSystemPrompt}
                              onChange={(e) => setCustomSystemPrompt(e.target.value)}
                              rows="6"
                              placeholder="Введіть системний промпт, який буде використовуватися для формування відповідей..."
                              className="w-full pl-12 pr-4 py-3.5 bg-white border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-gray-900 focus:border-transparent transition-all duration-200 text-sm font-mono shadow-sm hover:shadow-md focus:shadow-lg placeholder:text-gray-400 resize-none"
                            />
                          </div>
                          <p className="mt-2 text-xs text-gray-500">
                            Системний промпт визначає поведінку AI при формуванні відповідей на основі знайдених документів
                          </p>
                </div>
                      )}
                </div>
              </div>
                ) : (
                  <div className="p-8 border-2 border-dashed border-gray-200 rounded-2xl bg-gradient-to-br from-gray-50 to-white text-center">
                    <div className="w-12 h-12 rounded-full bg-gray-100 flex items-center justify-center mx-auto mb-3">
                      <svg className="w-6 h-6 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" />
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
                      </svg>
                    </div>
                    <p className="text-sm font-medium text-gray-700">
                      Використовуються налаштування за замовчуванням
                    </p>
                    <p className="text-xs text-gray-500 mt-1">
                      Натисніть "Показати розширені налаштування" для кастомізації
                    </p>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Navigation Buttons */}
          <div className="flex items-center justify-between pt-8 border-t border-gray-200">
            <button
              type="button"
              onClick={handlePrevious}
              disabled={currentStep === 1 || isCreating}
              className="px-6 py-3 text-sm font-medium text-gray-700 bg-white border-2 border-gray-200 rounded-xl hover:bg-gray-50 hover:border-gray-300 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer transition-all duration-200 shadow-sm hover:shadow-md disabled:shadow-sm"
            >
              Назад
            </button>

            {currentStep < totalSteps ? (
              <button
                type="button"
                onClick={handleNext}
                disabled={!canGoToNextStep() || isCreating}
                className="px-8 py-3 text-sm font-medium text-white bg-gray-900 rounded-xl hover:bg-gray-800 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer transition-all duration-200 shadow-lg hover:shadow-xl disabled:shadow-md"
              >
                Далі
              </button>
            ) : (
              <button
                type="submit"
                disabled={isCreating || !canGoToNextStep()}
                className="px-8 py-3 text-sm font-medium text-white bg-gray-900 rounded-xl hover:bg-gray-800 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer transition-all duration-200 shadow-lg hover:shadow-xl disabled:shadow-md flex items-center gap-2"
              >
                {isCreating && (
                  <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin"></div>
                )}
                Створити блокнот
              </button>
            )}
          </div>
        </form>

        {/* Add Documents Modal */}
        <AddDocumentsModal
          isOpen={showAddModal}
          onClose={() => setShowAddModal(false)}
          onSubmit={handleAddDocuments}
          isSubmitting={false}
        />
      </div>
    </div>
  );
};

export default CreateNotebookTab;
