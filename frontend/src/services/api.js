// API Service for communicating with Flask backend

const API_BASE = '/api';

// Helper function for making API requests
async function apiRequest(endpoint, options = {}) {
  const url = `${API_BASE}${endpoint}`;
  
  try {
    const response = await fetch(url, {
      ...options,
      credentials: options.credentials || 'include', // Include cookies for session
      headers: {
        ...options.headers,
      },
      signal: options.signal, // Support AbortController
    });

    // Handle non-JSON responses (like errors)
    const contentType = response.headers.get('content-type');
    if (contentType && contentType.includes('application/json')) {
      return await response.json();
    } else {
      throw new Error('Invalid response from server');
    }
  } catch (error) {
    // Re-throw abort errors as-is
    if (error.name === 'AbortError') {
      throw error;
    }
    console.error('API request failed:', error);
    throw error;
  }
}

// Chat & Corpora APIs
export const corporaAPI = {
  list: () => apiRequest('/notebooks'),
  
  query: (corpusName, query, history = [], similarityTopK = 1, customSystemPrompt = null, settings = null) => {
    // Prepare history in the format expected by backend
    const formattedHistory = history
      .filter(msg => msg.type === 'user' || msg.type === 'assistant')
      .map(msg => {
        let content = '';
        if (msg.type === 'user') {
          content = msg.text || '';
        } else if (msg.type === 'assistant') {
          // Assistant messages can have text directly or in contexts array
          content = msg.text || (msg.contexts && msg.contexts.length > 0 && msg.contexts[0]?.text) || '';
        }
        return {
          role: msg.type === 'assistant' ? 'assistant' : 'user',
          content: content,
        };
      })
      .filter(msg => msg.content && msg.content.trim()); // Remove empty messages
    
    const requestBody = { 
      corpus_name: corpusName, 
      query, 
      history: formattedHistory,
      similarity_top_k: similarityTopK
    };
    
    // Add settings from notebook if provided
    if (settings) {
      if (settings.top_k !== undefined) {
        requestBody.top_k = settings.top_k;
      }
      if (settings.temperature !== undefined) {
        requestBody.temperature = settings.temperature;
      }
      if (settings.enable_reranking !== undefined) {
        requestBody.enable_reranking = settings.enable_reranking;
      }
      if (settings.use_custom_prompt && settings.custom_system_prompt) {
        requestBody.custom_system_prompt = settings.custom_system_prompt;
        requestBody.use_google_system_prompt = false;
      }
    }
    
    // Add custom system prompt if provided (legacy support)
    if (customSystemPrompt) {
      requestBody.custom_system_prompt = customSystemPrompt;
      requestBody.use_google_system_prompt = false;  // Disable Google's prompt when using custom
    }
    
    return apiRequest('/query', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(requestBody),
    });
  },
  
};

// Query API (for generative responses)
export const queryAPI = {
  query: (corpusName, query, history = []) => {
    // Prepare history in the format expected by backend
    const formattedHistory = history
      .filter(msg => msg.type === 'user' || msg.type === 'assistant')
      .map(msg => {
        let content = '';
        if (msg.type === 'user') {
          content = msg.text || '';
        } else if (msg.type === 'assistant') {
          // Assistant messages can have text directly or in contexts array
          content = msg.text || (msg.contexts && msg.contexts.length > 0 && msg.contexts[0]?.text) || '';
        }
        return {
          role: msg.type === 'assistant' ? 'assistant' : 'user',
          content: content,
        };
      })
      .filter(msg => msg.content && msg.content.trim()); // Remove empty messages
    
    return apiRequest('/query', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ 
        corpus_name: corpusName, 
        query,
        history: formattedHistory 
      }),
    });
  },
};

// Notebook Management APIs (RAG backend)
export const ragAPI = {
  list: () => apiRequest('/rags'),
  
  get: (ragId) => apiRequest(`/rags/${ragId}`),
  
  create: (name, description, displayName) => 
    apiRequest('/rags', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, description, display_name: displayName }),
    }),
  
  uploadFile: (ragId, file) => {
    const formData = new FormData();
    formData.append('file', file);
    
    return apiRequest(`/rags/${ragId}/upload`, {
      method: 'POST',
      body: formData,
    });
  },
  
  getBuckets: (ragId) => apiRequest(`/rags/${ragId}/buckets`),
  
  getDocuments: (ragId) => apiRequest(`/rags/${ragId}/documents`),
  
  getImports: (ragId) => apiRequest(`/rags/${ragId}/imports`),
  
  delete: (ragId) => 
    apiRequest(`/rags/${ragId}`, {
      method: 'DELETE',
    }),
};

// Notebook APIs
export const notebookAPI = {
  create: (name, description, files) => {
    const formData = new FormData();
    formData.append('name', name);
    if (description) {
      formData.append('description', description);
    }
    files.forEach(file => {
      formData.append('files', file);
    });
    
    return apiRequest('/notebooks', {
      method: 'POST',
      body: formData,
    });
  },
  
  createWithDocuments: (name, description, documents, settings = null) => {
    const formData = new FormData();
    formData.append('name', name);
    if (description) {
      formData.append('description', description);
    }
    
    // Add settings if provided
    if (settings) {
      formData.append('settings', JSON.stringify(settings));
    }
    
    // Add documents with their types
    documents.forEach((doc, index) => {
      if (doc.type === 'file') {
        formData.append('files', doc.data);
      } else if (doc.type === 'url') {
        formData.append(`url_${index}`, doc.data);
      } else if (doc.type === 'google_drive') {
        formData.append(`google_drive_${index}`, doc.data); // file_id
      } else if (doc.type === 'google_doc_url') {
        formData.append(`google_doc_url_${index}`, doc.data); // URL
      } else if (doc.type === 'clickup') {
        formData.append(`clickup_${index}`, JSON.stringify(doc.data)); // { task_id, attachment_id }
      } else if (doc.type === 'clickup_url') {
        formData.append(`clickup_url_${index}`, doc.data); // URL
        // Also pass workspace_id if available in doc info
        if (doc.info?.workspace_id) {
          formData.append(`clickup_url_${index}_workspace_id`, doc.info.workspace_id);
        }
        // Also pass page_ids if available in doc info
        if (doc.info?.page_ids !== undefined) {
          // If page_ids is null, it means all pages, so we don't send it
          // If page_ids is an array, send it as JSON
          if (doc.info.page_ids !== null && Array.isArray(doc.info.page_ids)) {
            formData.append(`clickup_url_${index}_page_ids`, JSON.stringify(doc.info.page_ids));
          }
        }
      }
    });
    
    return apiRequest('/notebooks/create-with-documents', {
      method: 'POST',
      body: formData,
    });
  },
  
  getByRagId: (ragId) => apiRequest(`/api/rags/${ragId}`),
  
  getById: (notebookId) => apiRequest(`/notebooks/${notebookId}`),
  
  get: (notebookId) => apiRequest(`/notebooks/${notebookId}`),
  
  getStatus: (notebookId) => apiRequest(`/notebooks/${notebookId}/status`),
  
  update: (notebookId, data) => 
    apiRequest(`/notebooks/${notebookId}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  
  addFiles: (notebookId, files) => {
    const formData = new FormData();
    files.forEach(file => {
      formData.append('files', file);
    });
    
    return apiRequest(`/notebooks/${notebookId}/files`, {
      method: 'POST',
      body: formData,
    });
  },
  
  addFromUrl: (notebookId, url) => 
    apiRequest(`/notebooks/${notebookId}/add-url`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url }),
    }),
  
  deleteDocument: (notebookId, documentId) => 
    apiRequest(`/notebooks/${notebookId}/documents/${documentId}`, {
      method: 'DELETE',
    }),
  
  addGoogleDoc: (notebookId, url) => 
    apiRequest(`/notebooks/${notebookId}/add-google-doc`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url }),
    }),
  
  addGoogleDrive: (notebookId, fileId) => 
    apiRequest(`/notebooks/${notebookId}/add-google-drive`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ file_id: fileId }),
    }),
  
  addClickUp: (notebookId, taskId, attachmentId) => 
    apiRequest(`/notebooks/${notebookId}/add-clickup`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ task_id: taskId, attachment_id: attachmentId }),
    }),
  
  addClickUpUrl: (notebookId, url, attachmentId, workspaceId, pageIds) => 
    apiRequest(`/notebooks/${notebookId}/add-clickup-url`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url, attachment_id: attachmentId, workspace_id: workspaceId, page_ids: pageIds }),
    }),
};

// Google OAuth APIs
export const googleAuthAPI = {
  authorize: () => apiRequest('/auth/google/authorize'),
  
  exchangeToken: (code, state) => 
    apiRequest('/auth/google/token', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code, state }),
    }),
  
  status: () => apiRequest('/auth/google/status'),
  
  disconnect: () => 
    apiRequest('/auth/google/disconnect', {
      method: 'POST',
    }),
};

// Google Drive APIs
export const googleDriveAPI = {
  listFiles: (query, maxResults, signal) => {
    const params = new URLSearchParams();
    if (query) params.append('query', query);
    if (maxResults) params.append('max_results', maxResults);
    
    return apiRequest(`/google-drive/files?${params.toString()}`, {
      signal,
    });
  },
};

// Authentication APIs
export const authAPI = {
  login: (email, password) => 
    apiRequest('/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
      credentials: 'include', // Important for session cookies
    }),
  
  register: (email, password) => 
    apiRequest('/auth/register', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
      credentials: 'include',
    }),
  
  logout: () => 
    apiRequest('/auth/logout', {
      method: 'POST',
      credentials: 'include',
    }),
  
  status: () => 
    apiRequest('/auth/status', {
      credentials: 'include',
    }),
};

// ClickUp APIs
export const clickupAPI = {
  listWorkspaces: (signal) => {
    return apiRequest('/clickup/workspaces', {
      signal,
    });
  },
  
  listDocs: (workspaceId, signal) => {
    // Load all docs - search is handled client-side
    return apiRequest(`/clickup/workspaces/${workspaceId}/docs`, {
      signal,
    });
  },
  
  getDocPages: (workspaceId, docId, signal) => {
    return apiRequest(`/clickup/workspaces/${workspaceId}/docs/${docId}/pages`, {
      signal,
    });
  },
  
  listTasks: (listId, spaceId, folderId, query, signal) => {
    const params = new URLSearchParams();
    if (listId) params.append('list_id', listId);
    if (spaceId) params.append('space_id', spaceId);
    if (folderId) params.append('folder_id', folderId);
    if (query) params.append('query', query);
    
    return apiRequest(`/clickup/tasks?${params.toString()}`, {
      signal,
    });
  },
  
  getTaskAttachments: (taskId, signal) => {
    return apiRequest(`/clickup/tasks/${taskId}/attachments`, {
      signal,
    });
  },
  
  getApiToken: () => {
    return apiRequest('/clickup/api-token', {
      method: 'GET',
      credentials: 'include',
    });
  },
  
  saveApiToken: (apiToken) => {
    return apiRequest('/clickup/api-token', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ api_token: apiToken }),
      credentials: 'include',
    });
  },
  
  updateApiToken: (apiToken) => {
    return apiRequest('/clickup/api-token', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ api_token: apiToken }),
      credentials: 'include',
    });
  },
  
  deleteApiToken: () => {
    return apiRequest('/clickup/api-token', {
      method: 'DELETE',
      credentials: 'include',
    });
  },
};

// API Keys APIs
export const apiKeysAPI = {
  list: () => {
    return apiRequest('/api-keys', {
      method: 'GET',
      credentials: 'include',
    });
  },
  
  create: (name) => {
    return apiRequest('/api-keys', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name }),
      credentials: 'include',
    });
  },
  
  delete: (keyId) => {
    return apiRequest(`/api-keys/${keyId}`, {
      method: 'DELETE',
      credentials: 'include',
    });
  },
};

// Public RAG Chat API (using API key)
export const ragChatAPI = {
  chat: (apiKey, notebookUuid, query, history = [], options = {}) => {
    const headers = {
      'Content-Type': 'application/json',
      'X-API-Key': apiKey,
    };
    
    const body = {
      query,
      history,
      ...options,
    };
    
    return apiRequest(`/notebooks/${notebookUuid}/chat`, {
      method: 'POST',
      headers,
      body: JSON.stringify(body),
      credentials: 'omit', // Don't send cookies for API key auth
    });
  },
};

