import { useState, useRef, useCallback } from 'react';
import { useApp } from '../contexts/AppContext';
import GoogleDrivePicker from './GoogleDrivePicker';
import ClickUpPicker from './ClickUpPicker';

const AddDocumentsModal = ({ isOpen, onClose, onSubmit, isSubmitting = false }) => {
  const { showNotification } = useApp();
  const [addMethod, setAddMethod] = useState('file');
  const [urlInput, setUrlInput] = useState('');
  const [clickupUrl, setClickupUrl] = useState('');
  const [isDragging, setIsDragging] = useState(false);
  const [selectedFiles, setSelectedFiles] = useState([]);
  const fileInputRef = useRef(null);
  const dropZoneRef = useRef(null);

  const handleClose = () => {
    setAddMethod('file');
    setUrlInput('');
    setClickupUrl('');
    setSelectedFiles([]);
    setIsDragging(false);
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
    onClose();
  };

  const handleFileSelect = useCallback((files) => {
    const fileArray = Array.from(files);
    setSelectedFiles(fileArray);
  }, []);

  const handleDragOver = useCallback((e) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(true);
  }, []);

  const handleDragLeave = useCallback((e) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);
  }, []);

  const handleDrop = useCallback((e) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);

    const files = e.dataTransfer.files;
    if (files.length > 0) {
      handleFileSelect(files);
      if (fileInputRef.current) {
        fileInputRef.current.files = files;
      }
    }
  }, [handleFileSelect]);

  const formatFileSize = (bytes) => {
    if (!bytes) return '0 B';
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  };

  const removeFile = (index) => {
    const newFiles = selectedFiles.filter((_, i) => i !== index);
    setSelectedFiles(newFiles);
    if (fileInputRef.current) {
      const dt = new DataTransfer();
      newFiles.forEach(file => dt.items.add(file));
      fileInputRef.current.files = dt.files;
    }
  };

  const handleSubmit = (e) => {
    e.preventDefault();

    if (addMethod === 'file') {
      const files = selectedFiles.length > 0 ? selectedFiles : Array.from(fileInputRef.current?.files || []);
      if (!files || files.length === 0) {
        showNotification('Please select files', 'error');
        return;
      }
      onSubmit({ method: 'file', data: files });
    } else if (addMethod === 'url') {
      if (!urlInput.trim()) {
        showNotification('Please enter URL', 'error');
        return;
      }
      onSubmit({ method: 'url', data: urlInput });
    } else if (addMethod === 'clickup') {
      if (!clickupUrl.trim()) {
        showNotification('Please enter ClickUp task URL', 'error');
        return;
      }
      onSubmit({ method: 'clickup_url', data: clickupUrl });
    }
  };

  const handleDriveFileSelect = async (fileId, fileInfo) => {
    try {
      await onSubmit({ method: 'google_drive', data: fileId, fileInfo: fileInfo });
    } catch (error) {
      console.error('Error adding Google Drive file:', error);
    }
  };

  const handleClickUpFileSelect = async (docUrl, fileInfo) => {
    try {
      await onSubmit({ 
        method: 'clickup_url', 
        data: docUrl,
        fileInfo: fileInfo 
      });
    } catch (error) {
      console.error('Error adding ClickUp doc:', error);
    }
  };


  if (!isOpen) return null;

  return (
    <div 
      className="fixed inset-0 bg-gray-900/20 backdrop-blur-sm z-50 flex items-center justify-center p-4 animate-in fade-in duration-200"
      onClick={handleClose}
    >
      <div 
        className="bg-white rounded-2xl shadow-lg max-w-3xl w-full max-h-[90vh] overflow-hidden flex flex-col animate-in zoom-in-95 duration-200 border border-gray-200/50"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-8 py-5 border-b border-gray-100">
          <div>
            <h2 className="text-xl font-medium text-gray-900">Add Documents</h2>
            <p className="text-sm text-gray-500 mt-0.5">Import files from various sources</p>
          </div>
          <button 
            className="text-gray-400 hover:text-gray-600 transition-colors duration-150 p-1.5 hover:bg-gray-50 rounded-lg cursor-pointer"
            onClick={handleClose}
            aria-label="Close"
          >
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>

        {/* Scrollable Content */}
        <div className="flex-1 overflow-y-auto">
          <div className="p-8">
            {/* Method Selection - Soft Card Style */}
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-6">
              {[
                { 
                  id: 'file', 
                  label: 'Upload', 
                  description: 'Local files',
                  icon: (
                    <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12" />
                    </svg>
                  )
                },
                { 
                  id: 'url', 
                  label: 'URL', 
                  description: 'Web link',
                  icon: (
                    <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M13.828 10.172a4 4 0 00-5.656 0l-4 4a4 4 0 105.656 5.656l1.102-1.101m-.758-4.899a4 4 0 005.656 0l4-4a4 4 0 00-5.656-5.656l-1.1 1.1" />
                    </svg>
                  )
                },
                { 
                  id: 'google_drive', 
                  label: 'Drive', 
                  description: 'Google',
                  icon: (
                    <img 
                      src="https://images.icon-icons.com/2642/PNG/512/google_drive_logo_icon_159334.png" 
                      alt="Google Drive" 
                      className="w-5 h-5"
                    />
                  )
                },
                { 
                  id: 'clickup', 
                  label: 'ClickUp', 
                  description: 'Docs',
                  icon: (
                    <img 
                      src="https://clickup.com/images/for-se-page/clickup.png" 
                      alt="ClickUp" 
                      className="w-5 h-5"
                    />
                  )
                }
              ].map((method) => (
                <button
                  key={method.id}
                  type="button"
                  onClick={() => setAddMethod(method.id)}
                  className={`relative p-4 rounded-xl transition-all duration-200 text-left cursor-pointer ${
                    addMethod === method.id
                      ? 'bg-gray-100 border-2 border-gray-300'
                      : 'bg-white border border-gray-200 hover:border-gray-300 hover:bg-gray-50'
                  }`}
                >
                  <div className="flex flex-col gap-2.5">
                    <div className="flex items-center justify-center w-9 h-9 rounded-lg bg-gray-50">
                      <div className="text-gray-600">
                        {method.icon}
                      </div>
                    </div>
                    <div>
                      <div className="text-sm font-medium text-gray-900 mb-0.5">
                        {method.label}
                      </div>
                      <div className="text-xs text-gray-500">
                        {method.description}
                      </div>
                    </div>
                  </div>
                  {addMethod === method.id && (
                    <div className="absolute top-2.5 right-2.5">
                      <div className="w-1.5 h-1.5 bg-gray-600 rounded-full"></div>
                    </div>
                  )}
                </button>
              ))}
            </div>

            <form onSubmit={handleSubmit}>
              {/* File Upload */}
              {addMethod === 'file' && (
                <div className="space-y-5 animate-in fade-in slide-in-from-bottom-2 duration-300">
                  <div 
                    ref={dropZoneRef}
                    onDragOver={handleDragOver}
                    onDragLeave={handleDragLeave}
                    onDrop={handleDrop}
                    className={`border-2 border-dashed rounded-xl p-10 text-center transition-all duration-200 ${
                      isDragging 
                        ? 'border-gray-400 bg-gray-50' 
                        : 'border-gray-200 hover:border-gray-300 bg-gray-50/30'
                    }`}
                  >
                    <div className="flex flex-col items-center gap-3">
                      <div className={`w-16 h-16 rounded-xl flex items-center justify-center transition-all duration-200 ${
                        isDragging ? 'bg-gray-200' : 'bg-gray-100'
                      }`}>
                        <svg className="w-8 h-8 text-gray-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12" />
                        </svg>
                      </div>
                      <div>
                        <p className="text-sm font-medium text-gray-700 mb-1.5">
                          {isDragging ? 'Drop files here' : 'Drag & drop files here'}
                        </p>
                        <p className="text-xs text-gray-500 mb-3">or</p>
                        <label htmlFor="file-input-modal" className="inline-block">
                          <span className="px-5 py-2.5 bg-gray-800 text-white text-sm font-medium rounded-lg hover:bg-gray-700 cursor-pointer transition-colors duration-150">
                            Browse Files
                          </span>
                          <input
                            ref={fileInputRef}
                            id="file-input-modal"
                            type="file"
                            multiple
                            accept=".pdf,.txt,.md,.doc,.docx"
                            disabled={isSubmitting}
                            onChange={(e) => handleFileSelect(e.target.files)}
                            className="hidden"
                          />
                        </label>
                      </div>
                      <p className="text-xs text-gray-400 mt-1">
                        PDF, TXT, MD, DOC, DOCX
                      </p>
                    </div>
                  </div>

                  {/* Selected Files List */}
                  {selectedFiles.length > 0 && (
                    <div className="space-y-3">
                      <div className="flex items-center justify-between">
                        <h3 className="text-sm font-medium text-gray-700">
                          {selectedFiles.length} {selectedFiles.length === 1 ? 'file' : 'files'} selected
                        </h3>
                        <button
                          type="button"
                          onClick={() => {
                            setSelectedFiles([]);
                            if (fileInputRef.current) {
                              fileInputRef.current.value = '';
                            }
                          }}
                          className="text-xs text-gray-500 hover:text-gray-700 transition-colors cursor-pointer"
                        >
                          Clear all
                        </button>
                      </div>
                      <div className="space-y-2 max-h-56 overflow-y-auto">
                        {selectedFiles.map((file, index) => (
                          <div
                            key={index}
                            className="flex items-center gap-3 p-3 bg-white rounded-lg border border-gray-200 hover:border-gray-300 transition-all duration-150 animate-in fade-in slide-in-from-left"
                            style={{ animationDelay: `${index * 30}ms` }}
                          >
                            <div className="w-10 h-10 bg-gray-50 rounded-lg flex items-center justify-center flex-shrink-0">
                              <svg className="w-5 h-5 text-gray-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
                              </svg>
                            </div>
                            <div className="flex-1 min-w-0">
                              <p className="text-sm font-medium text-gray-900 truncate">{file.name}</p>
                              <p className="text-xs text-gray-500 mt-0.5">{formatFileSize(file.size)}</p>
                            </div>
                            <button
                              type="button"
                              onClick={() => removeFile(index)}
                              className="text-gray-400 hover:text-gray-600 transition-colors p-1.5 hover:bg-gray-50 rounded-md cursor-pointer"
                              aria-label="Remove file"
                            >
                              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M6 18L18 6M6 6l12 12" />
                              </svg>
                            </button>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  <button 
                    type="submit"
                    disabled={isSubmitting || selectedFiles.length === 0}
                    className="w-full px-6 py-3 bg-gray-800 text-white rounded-lg hover:bg-gray-700 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer transition-colors duration-150 text-sm font-medium flex items-center justify-center gap-2"
                  >
                    {isSubmitting ? (
                      <>
                        <div className="animate-spin rounded-full h-4 w-4 border-2 border-white border-t-transparent"></div>
                        <span>Uploading {selectedFiles.length} file{selectedFiles.length !== 1 ? 's' : ''}...</span>
                      </>
                    ) : (
                      <>
                        <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M12 4v16m8-8H4" />
                        </svg>
                        <span>Add {selectedFiles.length > 0 ? `${selectedFiles.length} ` : ''}File{selectedFiles.length !== 1 ? 's' : ''}</span>
                      </>
                    )}
                  </button>
              </div>
            )}

              {/* URL Input */}
              {addMethod === 'url' && (
                <div className="space-y-5 animate-in fade-in slide-in-from-bottom-2 duration-300">
                  <div>
                    <label htmlFor="url-input" className="block text-sm font-medium text-gray-700 mb-2">
                      Web URL
                    </label>
                    <div className="relative">
                      <div className="absolute left-3 top-1/2 transform -translate-y-1/2 text-gray-400">
                        <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M13.828 10.172a4 4 0 00-5.656 0l-4 4a4 4 0 105.656 5.656l1.102-1.101m-.758-4.899a4 4 0 005.656 0l4-4a4 4 0 00-5.656-5.656l-1.1 1.1" />
                        </svg>
                      </div>
                      <input
                        id="url-input"
                        type="url"
                        value={urlInput}
                        onChange={(e) => setUrlInput(e.target.value)}
                        placeholder="https://example.com/page"
                        className="w-full pl-10 pr-4 py-3 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-1 focus:ring-gray-400 focus:border-gray-400 disabled:bg-gray-50 transition-all duration-150 bg-white"
                        disabled={isSubmitting}
                      />
                    </div>
                    <div className="mt-3 p-3 bg-gray-50 rounded-lg border border-gray-200">
                      <p className="text-xs font-medium text-gray-600 mb-1.5">Supported sources</p>
                      <ul className="text-xs text-gray-500 space-y-1">
                        <li className="flex items-center gap-2">
                          <span className="w-1 h-1 bg-gray-400 rounded-full"></span>
                          Web pages and articles
                        </li>
                        <li className="flex items-center gap-2">
                          <span className="w-1 h-1 bg-gray-400 rounded-full"></span>
                          Wikipedia pages
                        </li>
                        <li className="flex items-center gap-2">
                          <span className="w-1 h-1 bg-gray-400 rounded-full"></span>
                          Direct links to PDF/MD/TXT files
                        </li>
                      </ul>
                    </div>
                  </div>
                  <button 
                    type="submit"
                    disabled={isSubmitting || !urlInput.trim()}
                    className="w-full px-6 py-3 bg-gray-800 text-white rounded-lg hover:bg-gray-700 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer transition-colors duration-150 text-sm font-medium flex items-center justify-center gap-2"
                  >
                    {isSubmitting ? (
                      <>
                        <div className="animate-spin rounded-full h-4 w-4 border-2 border-white border-t-transparent"></div>
                        <span>Importing...</span>
                      </>
                    ) : (
                      <>
                        <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M12 4v16m8-8H4" />
                        </svg>
                        <span>Import from URL</span>
                      </>
                    )}
                  </button>
                </div>
              )}

              {/* Google Drive */}
              {addMethod === 'google_drive' && (
                <div className="animate-in fade-in slide-in-from-bottom-2 duration-300">
                  <GoogleDrivePicker
                    onSelectFile={handleDriveFileSelect}
                    onClose={handleClose}
                    isSubmitting={isSubmitting}
                  />
                </div>
              )}

              {/* ClickUp */}
              {addMethod === 'clickup' && (
                <div className="animate-in fade-in slide-in-from-bottom-2 duration-300">
                  <ClickUpPicker
                    onSelectFile={handleClickUpFileSelect}
                    onClose={handleClose}
                    isSubmitting={isSubmitting}
                  />
                </div>
              )}
          </form>
          </div>
        </div>
      </div>
    </div>
  );
};

export default AddDocumentsModal;

