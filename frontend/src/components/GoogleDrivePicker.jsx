import { useState, useEffect, useRef, useCallback } from 'react';
import { useLocation } from 'react-router-dom';
import { googleDriveAPI, googleAuthAPI } from '../services/api';
import { useApp } from '../contexts/AppContext';

// Loading skeleton component
const FileSkeleton = () => (
  <div className="p-3 border-b border-gray-100 animate-pulse">
    <div className="flex items-start gap-3">
      <div className="w-6 h-6 bg-gray-200 rounded flex-shrink-0"></div>
      <div className="flex-1 min-w-0">
        <div className="h-4 bg-gray-200 rounded w-3/4 mb-2"></div>
        <div className="h-3 bg-gray-100 rounded w-1/2"></div>
      </div>
    </div>
  </div>
);

const GoogleDrivePicker = ({ onSelectFile, onClose, isSubmitting = false }) => {
  const { showNotification } = useApp();
  const location = useLocation();
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [isCheckingAuth, setIsCheckingAuth] = useState(true);
  const [files, setFiles] = useState([]);
  const [isLoading, setIsLoading] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedFileId, setSelectedFileId] = useState(null);
  const [fileTypeFilter, setFileTypeFilter] = useState('all'); // 'all', 'docs', 'pdf', 'markdown'
  const [focusedIndex, setFocusedIndex] = useState(-1);
  const debounceTimerRef = useRef(null);
  const abortControllerRef = useRef(null);
  const cacheRef = useRef(new Map()); // Cache for search results
  const listRef = useRef(null);
  const fileRefs = useRef({});

  const checkAuthStatus = useCallback(async () => {
    try {
      setIsCheckingAuth(true);
      const result = await googleAuthAPI.status();
      setIsAuthenticated(result.authenticated || false);
    } catch (error) {
      console.error('Error checking auth status:', error);
      setIsAuthenticated(false);
    } finally {
      setIsCheckingAuth(false);
    }
  }, []);

  useEffect(() => {
    checkAuthStatus();
    
    // Check if we just returned from Google auth
    const searchParams = new URLSearchParams(location.search);
    if (searchParams.get('google_auth') === 'success') {
      // Remove the parameter from URL
      window.history.replaceState({}, '', window.location.pathname);
      // Recheck auth status after a short delay
      setTimeout(() => {
        checkAuthStatus();
      }, 500);
    }
  }, [location, checkAuthStatus]);

  useEffect(() => {
    if (isAuthenticated) {
      // Cancel any pending request
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }
      
      // Clear previous timer
      if (debounceTimerRef.current) {
        clearTimeout(debounceTimerRef.current);
      }
      
      // For empty search, load immediately; for typed search, debounce 400ms (faster response)
      const delay = searchQuery.trim() ? 400 : 0;
      
      debounceTimerRef.current = setTimeout(() => {
        loadFiles();
      }, delay);
      
      // Cleanup function
      return () => {
        if (debounceTimerRef.current) {
          clearTimeout(debounceTimerRef.current);
        }
        if (abortControllerRef.current) {
          abortControllerRef.current.abort();
        }
      };
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isAuthenticated, searchQuery, fileTypeFilter]);

  const handleConnect = async () => {
    try {
      const result = await googleAuthAPI.authorize();
      if (result.success && result.authorization_url) {
        // Store state in localStorage for verification after redirect
        if (result.state) {
          localStorage.setItem('google_oauth_state', result.state);
        }
        window.location.href = result.authorization_url;
      } else {
        showNotification('Failed to start authentication', 'error');
      }
    } catch (error) {
      console.error('Error starting auth:', error);
      showNotification('Failed to connect to Google', 'error');
    }
  };

  const loadFiles = useCallback(async () => {
    const queryKey = `${searchQuery.trim().toLowerCase()}_${fileTypeFilter}`;
    
    // Check cache first (cache for 30 seconds)
    if (cacheRef.current.has(queryKey)) {
      const cached = cacheRef.current.get(queryKey);
      if (Date.now() - cached.timestamp < 30000) {
        setFiles(cached.files);
        return;
      } else {
        cacheRef.current.delete(queryKey);
      }
    }
    
    // Cancel any previous request
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    
    // Create new AbortController for this request
    abortControllerRef.current = new AbortController();
    const currentController = abortControllerRef.current;
    
    try {
      setIsLoading(true);
      let query = null;
      
      // Build query for Google Workspace files - escape single quotes in search query
      const escapedQuery = searchQuery.trim().replace(/'/g, "\\'");
      
      // Build mime type filter based on selected filter
      // Only allow: PDF, Google Docs, and Markdown files
      let mimeTypeFilter = '';
      if (fileTypeFilter === 'docs') {
        mimeTypeFilter = "mimeType='application/vnd.google-apps.document'";
      } else if (fileTypeFilter === 'pdf') {
        mimeTypeFilter = "mimeType='application/pdf'";
      } else if (fileTypeFilter === 'markdown') {
        // Markdown files: text/markdown, text/x-markdown, or files with .md extension
        mimeTypeFilter = "(mimeType='text/markdown' or mimeType='text/x-markdown' or name contains '.md')";
      } else {
        // 'all' - show PDF, Google Docs, and Markdown files only
        mimeTypeFilter = "(mimeType='application/vnd.google-apps.document' or mimeType='application/pdf' or mimeType='text/markdown' or mimeType='text/x-markdown' or name contains '.md')";
      }
      
      if (escapedQuery) {
        query = `name contains '${escapedQuery}' and ${mimeTypeFilter}`;
      } else {
        query = mimeTypeFilter;
      }
      
      const result = await googleDriveAPI.listFiles(query, 100, currentController.signal);
      
      // Check if request was aborted
      if (currentController.signal.aborted) {
        return;
      }
      
      if (result.success) {
        let filesList = result.files || [];
        
        // Sort by modified time (most recent first)
        filesList = filesList.sort((a, b) => {
          const timeA = a.modified_time ? new Date(a.modified_time).getTime() : 0;
          const timeB = b.modified_time ? new Date(b.modified_time).getTime() : 0;
          return timeB - timeA;
        });
        
        setFiles(filesList);
        
        // Cache the results (both empty and non-empty queries)
        cacheRef.current.set(queryKey, {
          files: filesList,
          timestamp: Date.now()
        });
      } else {
        if (result.requires_auth) {
          setIsAuthenticated(false);
          showNotification('Please reconnect your Google account', 'error');
        } else {
          showNotification(result.error || 'Failed to load files', 'error');
        }
      }
    } catch (error) {
      // Ignore abort errors
      if (error.name === 'AbortError' || currentController.signal.aborted) {
        return;
      }
      console.error('Error loading files:', error);
      showNotification('Failed to load files from Google Drive', 'error');
    } finally {
      // Only update loading state if this request wasn't aborted
      if (!currentController.signal.aborted) {
        setIsLoading(false);
      }
    }
  }, [searchQuery, fileTypeFilter, showNotification]);

  const handleSelect = async () => {
    if (selectedFileId && !isSubmitting) {
      try {
        // Find the selected file to get its name
        const selectedFile = files.find(f => f.id === selectedFileId);
        const fileInfo = selectedFile ? { id: selectedFileId, name: selectedFile.name } : { id: selectedFileId };
        await onSelectFile(selectedFileId, fileInfo);
      } catch (error) {
        console.error('Error in handleSelect:', error);
      }
    }
  };

  // Keyboard navigation
  useEffect(() => {
    const handleKeyDown = (e) => {
      if (isSubmitting || files.length === 0) return;

      if (e.key === 'ArrowDown') {
        e.preventDefault();
        setFocusedIndex(prev => {
          const next = prev < files.length - 1 ? prev + 1 : prev;
          if (next >= 0 && fileRefs.current[files[next]?.id]) {
            fileRefs.current[files[next].id].scrollIntoView({ behavior: 'smooth', block: 'nearest' });
          }
          return next;
        });
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        setFocusedIndex(prev => {
          const next = prev > 0 ? prev - 1 : 0;
          if (next >= 0 && fileRefs.current[files[next]?.id]) {
            fileRefs.current[files[next].id].scrollIntoView({ behavior: 'smooth', block: 'nearest' });
          }
          return next;
        });
      } else if (e.key === 'Enter' && focusedIndex >= 0 && focusedIndex < files.length) {
        e.preventDefault();
        const file = files[focusedIndex];
        if (file) {
          setSelectedFileId(file.id);
        }
      } else if (e.key === 'Escape') {
        setFocusedIndex(-1);
        setSearchQuery('');
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [files, focusedIndex, isSubmitting]);

  // Reset focused index when files change
  useEffect(() => {
    setFocusedIndex(-1);
  }, [files.length, searchQuery, fileTypeFilter]);

  const getFileIcon = (mimeType, fileName) => {
    if (mimeType === 'application/vnd.google-apps.document') {
      return '📄';
    } else if (mimeType === 'application/pdf') {
      return '📕';
    } else if (mimeType === 'text/markdown' || mimeType === 'text/x-markdown' || (fileName && fileName.endsWith('.md'))) {
      return '📝';
    } else {
      return '📎';
    }
  };

  const formatFileSize = (bytes) => {
    if (!bytes || bytes === '0') return '';
    const size = parseInt(bytes);
    if (size < 1024) return `${size} B`;
    if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
    return `${(size / (1024 * 1024)).toFixed(1)} MB`;
  };

  const formatDate = (dateString) => {
    if (!dateString) return '';
    const date = new Date(dateString);
    const now = new Date();
    const diffMs = now - date;
    const diffDays = Math.floor(diffMs / (1000 * 60 * 60 * 24));
    
    if (diffDays === 0) return 'Today';
    if (diffDays === 1) return 'Yesterday';
    if (diffDays < 7) return `${diffDays} days ago`;
    if (diffDays < 30) return `${Math.floor(diffDays / 7)} weeks ago`;
    if (diffDays < 365) return `${Math.floor(diffDays / 30)} months ago`;
    return date.toLocaleDateString();
  };

  if (isCheckingAuth) {
    return (
      <div className="flex items-center justify-center py-8">
        <div className="text-sm text-gray-600">Checking authentication...</div>
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="space-y-4">
        <p className="text-sm text-gray-600">
          Connect your Google account to access Google Docs and Drive files
        </p>
        <button
          onClick={handleConnect}
          className="w-full px-6 py-3 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors text-sm font-normal flex items-center justify-center gap-2 cursor-pointer"
        >
          <svg className="w-5 h-5" fill="currentColor" viewBox="0 0 24 24">
            <path d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" fill="#4285F4"/>
            <path d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" fill="#34A853"/>
            <path d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z" fill="#FBBC05"/>
            <path d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z" fill="#EA4335"/>
          </svg>
          Connect Google Account
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="space-y-3">
        <div>
          <label htmlFor="drive-search" className="block text-sm font-normal text-gray-900 mb-2">
            Search files
          </label>
          <div className="relative">
            <div className="absolute left-3 top-1/2 transform -translate-y-1/2 text-gray-400 pointer-events-none">
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
              </svg>
            </div>
            <input
              id="drive-search"
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search by name..."
              className="w-full pl-10 pr-10 py-3 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent disabled:bg-gray-50 transition-all duration-200"
              disabled={isSubmitting}
            />
            {isLoading && (
              <div className="absolute right-3 top-1/2 transform -translate-y-1/2">
                <div className="animate-spin rounded-full h-4 w-4 border-b-2 border-blue-600"></div>
              </div>
            )}
            {!isLoading && searchQuery && (
              <button
                onClick={() => setSearchQuery('')}
                className="absolute right-3 top-1/2 transform -translate-y-1/2 text-gray-400 hover:text-gray-600 transition-colors duration-150 cursor-pointer"
                aria-label="Clear search"
              >
                <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            )}
          </div>
          {searchQuery && (
            <div className="text-xs text-gray-500 mt-1 animate-in fade-in duration-200">
              Press <kbd className="px-1.5 py-0.5 bg-gray-100 rounded text-xs font-mono">Esc</kbd> to clear
            </div>
          )}
        </div>
        
        <div>
          <label className="block text-sm font-normal text-gray-900 mb-2">
            Filter by type
          </label>
          <div className="flex flex-wrap gap-2">
            {[
              { value: 'all', label: 'All', icon: '📁' },
              { value: 'docs', label: 'Docs', icon: '📄' },
              { value: 'pdf', label: 'PDF', icon: '📕' },
              { value: 'markdown', label: 'Markdown', icon: '📝' }
            ].map((filter) => (
              <button
                key={filter.value}
                type="button"
                onClick={() => setFileTypeFilter(filter.value)}
                className={`px-3 py-1.5 text-xs font-medium rounded-lg transition-all duration-200 transform ${
                  fileTypeFilter === filter.value
                    ? 'bg-gray-900 text-white shadow-md scale-105'
                    : 'bg-gray-100 text-gray-700 hover:bg-gray-200 hover:scale-105'
                } ${isSubmitting ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer'}`}
                disabled={isSubmitting}
              >
                <span className="mr-1">{filter.icon}</span>
                {filter.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {isLoading ? (
        <div className="border border-gray-200 rounded-lg max-h-80 overflow-hidden shadow-sm">
          {[...Array(5)].map((_, i) => (
            <FileSkeleton key={i} />
          ))}
        </div>
      ) : files.length === 0 ? (
        <div className="text-center py-12 animate-in fade-in duration-300">
          <div className="text-4xl mb-3 animate-bounce">🔍</div>
          <div className="text-sm font-medium text-gray-900 mb-1">No files found</div>
          <div className="text-xs text-gray-500">
            {searchQuery || fileTypeFilter !== 'all' 
              ? 'Try adjusting your search or filter'
              : 'No files available in your Google Drive'}
          </div>
          {(searchQuery || fileTypeFilter !== 'all') && (
            <button
              onClick={() => {
                setSearchQuery('');
                setFileTypeFilter('all');
              }}
              className="mt-4 px-4 py-2 text-xs text-blue-600 hover:text-blue-700 hover:bg-blue-50 rounded-lg transition-colors duration-200 cursor-pointer"
            >
              Clear filters
            </button>
          )}
        </div>
      ) : (
        <>
          <div 
            ref={listRef}
            className="border border-gray-200 rounded-lg max-h-80 overflow-y-auto shadow-sm focus-within:ring-2 focus-within:ring-blue-500 focus-within:border-blue-500 transition-all scroll-smooth"
            tabIndex={0}
          >
            {files.map((file, index) => {
              const isSelected = selectedFileId === file.id;
              const isFocused = focusedIndex === index;
              return (
              <div
                key={file.id}
                ref={el => fileRefs.current[file.id] = el}
                onClick={() => !isSubmitting && setSelectedFileId(file.id)}
                onMouseEnter={() => setFocusedIndex(index)}
                className={`p-3 border-b border-gray-100 last:border-b-0 cursor-pointer transition-all duration-200 animate-in fade-in slide-in-from-top-1 ${
                  isSelected 
                    ? 'bg-blue-50 border-l-4 border-l-blue-600 shadow-sm' 
                    : isFocused
                    ? 'bg-blue-50/50 border-l-4 border-l-blue-300'
                    : 'hover:bg-gray-50 hover:border-l-4 hover:border-l-gray-300'
                } ${isSubmitting ? 'opacity-50 cursor-not-allowed' : ''}`}
                role="button"
                tabIndex={-1}
                aria-selected={isSelected}
                aria-label={`Select ${file.name}`}
                style={{ animationDelay: `${index * 20}ms` }}
              >
                <div className="flex items-start gap-3">
                  <span className="text-xl flex-shrink-0 transition-transform duration-200 hover:scale-110">{getFileIcon(file.mime_type, file.name)}</span>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex-1 min-w-0" title={file.name}>
                        <div className="text-sm font-medium text-gray-900 truncate mb-1 group-hover:text-blue-600 transition-colors">
                          {file.name}
                        </div>
                        <div className="flex items-center gap-2 flex-wrap text-xs text-gray-500">
                          <span>
                            {file.mime_type === 'application/vnd.google-apps.document' ? 'Google Doc'
                              : file.mime_type === 'application/pdf' ? 'PDF'
                              : file.mime_type === 'text/markdown' || file.mime_type === 'text/x-markdown' || (file.name && file.name.endsWith('.md')) ? 'Markdown'
                              : 'File'}
                          </span>
                          {formatFileSize(file.size) && (
                            <>
                              <span>•</span>
                              <span>{formatFileSize(file.size)}</span>
                            </>
                          )}
                          {file.modified_time && (
                            <>
                              <span>•</span>
                              <span>{formatDate(file.modified_time)}</span>
                            </>
                          )}
                        </div>
                      </div>
                      {isSelected && (
                        <div className="flex-shrink-0">
                          <div className="w-5 h-5 rounded-full bg-blue-600 flex items-center justify-center shadow-sm animate-in fade-in duration-200">
                            <svg className="w-3 h-3 text-white" fill="currentColor" viewBox="0 0 20 20">
                              <path fillRule="evenodd" d="M16.707 5.293a1 1 0 010 1.414l-8 8a1 1 0 01-1.414 0l-4-4a1 1 0 011.414-1.414L8 12.586l7.293-7.293a1 1 0 011.414 0z" clipRule="evenodd" />
                            </svg>
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              </div>
              );
            })}
          </div>
          {files.length > 0 && (
            <div className="flex items-center justify-between text-xs text-gray-500 px-1">
              <span>
                Found {files.length} {files.length === 1 ? 'file' : 'files'}
              </span>
              {selectedFileId && (
                <span className="text-blue-600 font-medium">
                  {files.find(f => f.id === selectedFileId)?.name}
                </span>
              )}
            </div>
          )}
        </>
      )}

      <button
        onClick={handleSelect}
        disabled={isSubmitting || !selectedFileId}
        className="w-full px-6 py-3 bg-gray-900 text-white rounded-lg hover:bg-gray-800 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer transition-all duration-200 text-sm font-medium flex items-center justify-center gap-2 shadow-sm hover:shadow-md transform hover:-translate-y-0.5 disabled:transform-none"
      >
        {isSubmitting ? (
          <>
            <div className="animate-spin rounded-full h-4 w-4 border-b-2 border-white"></div>
            <span>Adding...</span>
          </>
        ) : (
          <>
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
            </svg>
            <span>Add Selected File</span>
          </>
        )}
      </button>
    </div>
  );
};

export default GoogleDrivePicker;

