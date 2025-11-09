import { useState, useEffect, useRef, useCallback } from 'react';
import { clickupAPI } from '../services/api';
import { useApp } from '../contexts/AppContext';

// Loading skeleton component
const DocSkeleton = () => (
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

const PageSkeleton = () => (
  <div className="p-3 border-b border-gray-100 animate-pulse">
    <div className="flex items-center gap-3">
      <div className="w-4 h-4 bg-gray-200 rounded"></div>
      <div className="flex-1 min-w-0">
        <div className="h-4 bg-gray-200 rounded w-2/3"></div>
      </div>
    </div>
  </div>
);

const ClickUpPicker = ({ onSelectFile, onClose, isSubmitting = false }) => {
  const { showNotification, switchTab } = useApp();
  const [workspaces, setWorkspaces] = useState([]);
  const [selectedWorkspaceId, setSelectedWorkspaceId] = useState(null);
  const [allDocs, setAllDocs] = useState([]); // All loaded docs (cached)
  const [docs, setDocs] = useState([]); // Filtered docs for display
  const [isLoadingWorkspaces, setIsLoadingWorkspaces] = useState(false);
  const [isLoadingDocs, setIsLoadingDocs] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedDocId, setSelectedDocId] = useState(null);
  const [workspacesError, setWorkspacesError] = useState(null);
  const [docPages, setDocPages] = useState([]); // Pages for selected document
  const [isLoadingPages, setIsLoadingPages] = useState(false);
  const [selectedPageIds, setSelectedPageIds] = useState([]); // Selected page IDs
  const [selectAllPages, setSelectAllPages] = useState(true); // Select all pages by default
  const [focusedIndex, setFocusedIndex] = useState(-1);
  const debounceTimerRef = useRef(null);
  const abortControllerRef = useRef(null);
  const pagesAbortControllerRef = useRef(null);
  const cacheRef = useRef(new Map()); // Cache for workspace -> all docs mapping
  const listRef = useRef(null);
  const docRefs = useRef({});

  // Load workspaces on mount
  useEffect(() => {
    loadWorkspaces();
  }, []);

  // Load all docs when workspace changes
  useEffect(() => {
    if (selectedWorkspaceId) {
      // Check cache first
      if (cacheRef.current.has(selectedWorkspaceId)) {
        const cached = cacheRef.current.get(selectedWorkspaceId);
        setAllDocs(cached.docs);
        applySearchFilter(cached.docs, searchQuery);
        return;
      }
      
      // Cancel any pending request
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }
      
      loadAllDocs();
      
      // Cleanup function
      return () => {
        if (abortControllerRef.current) {
          abortControllerRef.current.abort();
        }
      };
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedWorkspaceId]);

  // Apply search filter when search query changes
  useEffect(() => {
    if (selectedWorkspaceId && allDocs.length > 0) {
      // Debounce search
      if (debounceTimerRef.current) {
        clearTimeout(debounceTimerRef.current);
      }
      
      debounceTimerRef.current = setTimeout(() => {
        applySearchFilter(allDocs, searchQuery);
      }, 200); // Faster search response
      
      return () => {
        if (debounceTimerRef.current) {
          clearTimeout(debounceTimerRef.current);
        }
      };
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchQuery, allDocs]);

  // Load pages when document is selected
  useEffect(() => {
    if (selectedDocId && selectedWorkspaceId) {
      loadDocPages(selectedDocId);
    } else {
      setDocPages([]);
      setSelectedPageIds([]);
      setSelectAllPages(true);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedDocId, selectedWorkspaceId]);

  const loadWorkspaces = useCallback(async () => {
    try {
      setIsLoadingWorkspaces(true);
      setWorkspacesError(null);
      const result = await clickupAPI.listWorkspaces();
      
      if (result.success) {
        const workspacesList = result.workspaces || [];
        setWorkspaces(workspacesList);
        setWorkspacesError(null);
        
        // Auto-select first workspace if available
        if (workspacesList.length > 0 && !selectedWorkspaceId) {
          setSelectedWorkspaceId(workspacesList[0].id);
        }
      } else {
        const errorMsg = result.error || 'Failed to load workspaces';
        setWorkspacesError(errorMsg);
        if (result.requires_auth) {
          showNotification('ClickUp API token not configured. Please configure your API token in settings.', 'error');
        } else {
          showNotification(errorMsg, 'error');
        }
      }
    } catch (error) {
      console.error('Error loading workspaces:', error);
      const errorMsg = 'Failed to load workspaces from ClickUp';
      setWorkspacesError(errorMsg);
      showNotification(errorMsg, 'error');
    } finally {
      setIsLoadingWorkspaces(false);
    }
  }, [showNotification, selectedWorkspaceId]);

  const applySearchFilter = useCallback((docsToFilter, query) => {
    if (!query || !query.trim()) {
      // No search query - show all docs
      setDocs(docsToFilter);
      return;
    }
    
    // Client-side search by name
    const searchLower = query.trim().toLowerCase();
    const filtered = docsToFilter.filter(doc => 
      doc.name && doc.name.toLowerCase().includes(searchLower)
    );
    
    setDocs(filtered);
  }, []);

  const loadAllDocs = useCallback(async () => {
    if (!selectedWorkspaceId) return;
    
    // Cancel any previous request
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    
    // Create new AbortController for this request
    abortControllerRef.current = new AbortController();
    const currentController = abortControllerRef.current;
    
    try {
      setIsLoadingDocs(true);
      
      const result = await clickupAPI.listDocs(
        selectedWorkspaceId,
        currentController.signal
      );
      
      // Check if request was aborted
      if (currentController.signal.aborted) {
        return;
      }
      
      if (result.success) {
        let docsList = result.docs || [];
        
        // Sort by updated_at (most recent first)
        docsList = docsList.sort((a, b) => {
          const timeA = a.updated_at ? new Date(a.updated_at).getTime() : 0;
          const timeB = b.updated_at ? new Date(b.updated_at).getTime() : 0;
          return timeB - timeA;
        });
        
        // Cache all docs for this workspace
        cacheRef.current.set(selectedWorkspaceId, {
          docs: docsList,
          timestamp: Date.now()
        });
        
        // Store all docs and apply search filter
        setAllDocs(docsList);
        applySearchFilter(docsList, searchQuery);
      } else {
        if (result.requires_auth) {
          showNotification('ClickUp API token not configured. Please configure your API token in settings.', 'error');
        } else {
          showNotification(result.error || 'Failed to load docs', 'error');
        }
      }
    } catch (error) {
      // Ignore abort errors
      if (error.name === 'AbortError' || currentController.signal.aborted) {
        return;
      }
      console.error('Error loading ClickUp docs:', error);
      showNotification('Failed to load docs from ClickUp', 'error');
    } finally {
      // Only update loading state if this request wasn't aborted
      if (!currentController.signal.aborted) {
        setIsLoadingDocs(false);
      }
    }
  }, [selectedWorkspaceId, showNotification, searchQuery, applySearchFilter]);

  const loadDocPages = useCallback(async (docId) => {
    if (!selectedWorkspaceId || !docId) return;
    
    // Cancel any previous request
    if (pagesAbortControllerRef.current) {
      pagesAbortControllerRef.current.abort();
    }
    
    // Create new AbortController for this request
    pagesAbortControllerRef.current = new AbortController();
    const currentController = pagesAbortControllerRef.current;
    
    try {
      setIsLoadingPages(true);
      setDocPages([]);
      
      const result = await clickupAPI.getDocPages(
        selectedWorkspaceId,
        docId,
        currentController.signal
      );
      
      // Check if request was aborted
      if (currentController.signal.aborted) {
        return;
      }
      
      if (result.success) {
        const pagesList = result.pages || [];
        console.log('Loaded pages:', pagesList.length, 'pages');
        console.log('First few pages:', pagesList.slice(0, 5).map(p => ({ id: p.id, name: p.name, subpages_count: p.subpages_count })));
        setDocPages(pagesList);
        // If pages exist, select all by default
        if (pagesList.length > 0) {
          setSelectAllPages(true);
          setSelectedPageIds(pagesList.map(p => p.id));
        } else {
          setSelectAllPages(true);
          setSelectedPageIds([]);
        }
      } else {
        console.error('Failed to load doc pages:', result.error);
        setDocPages([]);
        setSelectAllPages(true);
        setSelectedPageIds([]);
      }
    } catch (error) {
      // Ignore abort errors
      if (error.name === 'AbortError' || currentController.signal.aborted) {
        return;
      }
      console.error('Error loading doc pages:', error);
      setDocPages([]);
      setSelectAllPages(true);
      setSelectedPageIds([]);
    } finally {
      // Only update loading state if this request wasn't aborted
      if (!currentController.signal.aborted) {
        setIsLoadingPages(false);
      }
    }
  }, [selectedWorkspaceId]);

  const handlePageToggle = (pageId) => {
    setSelectedPageIds(prev => {
      if (prev.includes(pageId)) {
        const newIds = prev.filter(id => id !== pageId);
        setSelectAllPages(newIds.length === 0);
        return newIds;
      } else {
        const newIds = [...prev, pageId];
        setSelectAllPages(newIds.length === docPages.length);
        return newIds;
      }
    });
  };

  const handleSelectAllToggle = () => {
    if (selectAllPages) {
      // Deselect all
      setSelectedPageIds([]);
      setSelectAllPages(false);
    } else {
      // Select all
      setSelectedPageIds(docPages.map(p => p.id));
      setSelectAllPages(true);
    }
  };

  // Keyboard navigation for docs
  useEffect(() => {
    const handleKeyDown = (e) => {
      if (isSubmitting || docs.length === 0) return;

      if (e.key === 'ArrowDown') {
        e.preventDefault();
        setFocusedIndex(prev => {
          const next = prev < docs.length - 1 ? prev + 1 : prev;
          if (next >= 0 && docRefs.current[docs[next]?.id]) {
            docRefs.current[docs[next].id].scrollIntoView({ behavior: 'smooth', block: 'nearest' });
          }
          return next;
        });
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        setFocusedIndex(prev => {
          const next = prev > 0 ? prev - 1 : 0;
          if (next >= 0 && docRefs.current[docs[next]?.id]) {
            docRefs.current[docs[next].id].scrollIntoView({ behavior: 'smooth', block: 'nearest' });
          }
          return next;
        });
      } else if (e.key === 'Enter' && focusedIndex >= 0 && focusedIndex < docs.length) {
        e.preventDefault();
        const doc = docs[focusedIndex];
        if (doc) {
          setSelectedDocId(doc.id);
        }
      } else if (e.key === 'Escape') {
        setFocusedIndex(-1);
        setSearchQuery('');
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [docs, focusedIndex, isSubmitting]);

  // Reset focused index when docs change
  useEffect(() => {
    setFocusedIndex(-1);
  }, [docs.length, searchQuery, selectedWorkspaceId]);

  const handleSelect = async () => {
    if (selectedDocId && selectedWorkspaceId && !isSubmitting) {
      try {
        // Find the selected doc to get its info
        const selectedDoc = docs.find(d => d.id === selectedDocId);
        
        // Get selected pages info
        const selectedPages = selectAllPages 
          ? docPages.map(p => ({ id: p.id, name: p.name || p.title || 'Untitled Page' }))
          : docPages
              .filter(p => selectedPageIds.includes(p.id))
              .map(p => ({ id: p.id, name: p.name || p.title || 'Untitled Page' }));
        
        const docInfo = selectedDoc ? {
          doc_id: selectedDocId,
          workspace_id: selectedWorkspaceId,
          name: selectedDoc.name,
          full_name: selectedDoc.name,
          page_ids: selectAllPages ? null : selectedPageIds, // null means all pages
          pages: selectedPages // Array of selected pages with names
        } : {
          doc_id: selectedDocId,
          workspace_id: selectedWorkspaceId,
          page_ids: selectAllPages ? null : selectedPageIds,
          pages: selectedPages
        };
        
        // Create URL from doc ID for fetching
        const docUrl = `https://app.clickup.com/doc/${selectedDocId}`;
        await onSelectFile(docUrl, docInfo);
      } catch (error) {
        console.error('Error in handleSelect:', error);
      }
    }
  };

  if (isLoadingWorkspaces) {
    return (
      <div className="flex items-center justify-center py-8">
        <div className="text-sm text-gray-600">Loading workspaces...</div>
      </div>
    );
  }

  if (workspaces.length === 0 && !isLoadingWorkspaces) {
    return (
      <div className="text-center py-8 text-sm text-gray-500">
        <div className="mb-2">No workspaces found.</div>
        {workspacesError && (
          <div className="text-xs text-red-500 mt-2 mb-2 bg-red-50 p-2 rounded">
            {workspacesError}
          </div>
        )}
        <div className="text-xs text-gray-400 mt-2">
          Please configure your ClickUp API token in settings.
          <br />
          Make sure the token is valid and has access to workspaces.
        </div>
        {workspacesError && workspacesError.includes('not configured') && (
          <div className="mt-4">
            <button
              onClick={() => {
                switchTab('management');
                if (onClose) onClose();
              }}
              className="text-xs text-blue-600 hover:text-blue-800 underline font-medium cursor-pointer"
            >
              Go to Settings →
            </button>
          </div>
        )}
      </div>
    );
  }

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

  return (
    <div className="space-y-4">
      <div>
        <label htmlFor="clickup-workspace" className="block text-sm font-normal text-gray-900 mb-2">
          Workspace <span className="text-gray-500">*</span>
        </label>
        <select
          id="clickup-workspace"
          value={selectedWorkspaceId || ''}
          onChange={(e) => {
            setSelectedWorkspaceId(e.target.value);
            setSelectedDocId(null); // Reset selection when workspace changes
            setAllDocs([]); // Clear all docs
            setDocs([]); // Clear filtered docs
            setSearchQuery(''); // Clear search
          }}
          className="w-full px-4 py-3 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-gray-300 focus:border-transparent disabled:bg-gray-50"
          disabled={isSubmitting}
        >
          <option value="">Select a workspace...</option>
          {workspaces.map((workspace) => (
            <option key={workspace.id} value={workspace.id}>
              {workspace.name} {workspace.team_name && `(${workspace.team_name})`}
            </option>
          ))}
        </select>
      </div>

      {selectedWorkspaceId && (
        <>
          <div>
            <label htmlFor="clickup-search" className="block text-sm font-normal text-gray-900 mb-2">
              Search docs
            </label>
            <div className="relative">
              <div className="absolute left-3 top-1/2 transform -translate-y-1/2 text-gray-400 pointer-events-none">
                <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
                </svg>
              </div>
              <input
                id="clickup-search"
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search by name..."
                className="w-full pl-10 pr-10 py-3 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent disabled:bg-gray-50 transition-all duration-200"
                disabled={isSubmitting}
              />
              {isLoadingDocs && (
                <div className="absolute right-3 top-1/2 transform -translate-y-1/2">
                  <div className="animate-spin rounded-full h-4 w-4 border-b-2 border-blue-600"></div>
                </div>
              )}
              {!isLoadingDocs && searchQuery && (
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

          {isLoadingDocs ? (
            <div className="border border-gray-200 rounded-lg max-h-64 overflow-hidden shadow-sm">
              {[...Array(5)].map((_, i) => (
                <DocSkeleton key={i} />
              ))}
            </div>
          ) : docs.length === 0 ? (
            <div className="text-center py-12">
              <div className="text-4xl mb-3">🔍</div>
              <div className="text-sm font-medium text-gray-900 mb-1">No docs found</div>
              <div className="text-xs text-gray-500">
                {searchQuery.trim() 
                  ? 'Try a different search query'
                  : 'No docs available in this workspace'}
              </div>
            </div>
          ) : (
            <>
              <div 
                ref={listRef}
                className="border border-gray-200 rounded-lg max-h-64 overflow-y-auto shadow-sm focus-within:ring-2 focus-within:ring-blue-500 focus-within:border-blue-500 transition-all scroll-smooth"
                tabIndex={0}
              >
                {docs.map((doc, index) => {
                  const isSelected = selectedDocId === doc.id;
                  const isFocused = focusedIndex === index;
                  return (
                    <div
                      key={doc.id}
                      ref={el => docRefs.current[doc.id] = el}
                      onClick={() => !isSubmitting && setSelectedDocId(doc.id)}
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
                      aria-label={`Select ${doc.name}`}
                      style={{ animationDelay: `${index * 20}ms` }}
                    >
                      <div className="flex items-start gap-3">
                        <span className="text-xl flex-shrink-0 transition-transform duration-200 hover:scale-110">📄</span>
                        <div className="flex-1 min-w-0">
                          <div className="flex items-start justify-between gap-2">
                            <div className="flex-1 min-w-0">
                              <div className="text-sm font-medium text-gray-900 truncate mb-1">
                                {doc.name}
                              </div>
                              {doc.updated_at && (
                                <div className="text-xs text-gray-500">
                                  Updated {formatDate(doc.updated_at)}
                                </div>
                              )}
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
              
              {/* Show count info */}
              {docs.length > 0 && (
                <div className="flex items-center justify-between text-xs text-gray-500 px-1">
                  <span>
                    {searchQuery.trim() ? (
                      <>Showing {docs.length} of {allDocs.length} {allDocs.length === 1 ? 'doc' : 'docs'}</>
                    ) : (
                      <>Found {docs.length} {docs.length === 1 ? 'doc' : 'docs'}</>
                    )}
                  </span>
                  {selectedDocId && (
                    <span className="text-blue-600 font-medium truncate max-w-[200px]">
                      {docs.find(d => d.id === selectedDocId)?.name}
                    </span>
                  )}
                </div>
              )}
            </>
          )}

          {/* Pages selection section */}
          {selectedDocId && (
            <div className="border-t border-gray-200 pt-4">
              <div className="flex items-center justify-between mb-3">
                <label className="block text-sm font-normal text-gray-900">
                  Select Pages
                </label>
                {docPages.length > 0 && (
                  <button
                    type="button"
                    onClick={handleSelectAllToggle}
                    className="text-xs text-gray-600 hover:text-gray-900 underline cursor-pointer disabled:cursor-not-allowed"
                    disabled={isSubmitting || isLoadingPages}
                  >
                    {selectAllPages ? 'Deselect All' : 'Select All'}
                  </button>
                )}
              </div>
              
              {isLoadingPages ? (
                <div className="border border-gray-200 rounded-lg max-h-48 overflow-hidden shadow-sm">
                  {[...Array(3)].map((_, i) => (
                    <PageSkeleton key={i} />
                  ))}
                </div>
              ) : docPages.length === 0 ? (
                <div className="text-center py-8">
                  <div className="text-3xl mb-2">📄</div>
                  <div className="text-sm text-gray-500">
                    {selectedDocId ? 'No pages found in this document.' : 'Select a document to see its pages.'}
                  </div>
                </div>
              ) : (
                <div className="border border-gray-200 rounded-lg max-h-48 overflow-y-auto shadow-sm">
                  {docPages.map((page) => {
                    const isPageSelected = selectedPageIds.includes(page.id);
                    return (
                      <div
                        key={page.id}
                        onClick={() => !isSubmitting && handlePageToggle(page.id)}
                        className={`p-3 border-b border-gray-100 last:border-b-0 cursor-pointer transition-all duration-150 ${
                          isPageSelected 
                            ? 'bg-blue-50 border-l-4 border-l-blue-600' 
                            : 'hover:bg-gray-50 hover:border-l-4 hover:border-l-gray-300'
                        } ${isSubmitting ? 'opacity-50 cursor-not-allowed' : ''}`}
                      >
                        <div className="flex items-center gap-3">
                          <input
                            type="checkbox"
                            checked={isPageSelected}
                            onChange={() => handlePageToggle(page.id)}
                            disabled={isSubmitting}
                            className="w-4 h-4 text-blue-600 border-gray-300 rounded focus:ring-blue-500 focus:ring-2"
                          />
                          <div className="flex-1 min-w-0">
                            <div className="flex items-center gap-2 flex-wrap">
                              <span className="text-sm font-medium text-gray-900 truncate">
                                {page.name || page.title || 'Untitled Page'}
                              </span>
                              {page.subpages_count > 0 && (
                                <span className="text-xs text-gray-500 bg-gray-100 px-2 py-0.5 rounded-full">
                                  {page.subpages_count} {page.subpages_count === 1 ? 'subpage' : 'subpages'}
                                </span>
                              )}
                            </div>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
              
              {docPages.length > 0 && (
                <div className="text-center text-xs text-gray-500 mt-2">
                  {selectAllPages ? (
                    <>All {docPages.length} {docPages.length === 1 ? 'page' : 'pages'} selected</>
                  ) : (
                    <>{selectedPageIds.length} of {docPages.length} {docPages.length === 1 ? 'page' : 'pages'} selected</>
                  )}
                </div>
              )}
            </div>
          )}

          <button
            onClick={handleSelect}
            disabled={isSubmitting || !selectedDocId || (docPages.length > 0 && !selectAllPages && selectedPageIds.length === 0)}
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
                <span>Add Selected Doc</span>
              </>
            )}
          </button>
        </>
      )}
    </div>
  );
};

export default ClickUpPicker;
