"""
ClickUp API integration for fetching files and documents from tasks.
Uses API token authentication.
"""

import os
import re
import json
import time
import hashlib
import requests
from typing import Dict, Optional, List
from urllib.parse import urlparse


CLICKUP_API_BASE = 'https://api.clickup.com/api/v2'
CLICKUP_API_V3_BASE = 'https://api.clickup.com/api/v3'

# Cache storage
_workspaces_cache: Dict[str, Dict] = {}  # Key: api_token_hash, Value: {data, timestamp}
_docs_cache: Dict[str, Dict] = {}  # Key: f"{api_token_hash}:{workspace_id}", Value: {data, timestamp}


def extract_task_id_from_url(url: str) -> Optional[str]:
    """
    Extract task ID from ClickUp URL.
    
    Supports formats:
    - https://app.clickup.com/t/TASK_ID
    - https://app.clickup.com/t/TASK_ID/
    - https://app.clickup.com/t/TASK_ID?view=...
    
    Args:
        url: ClickUp task URL
        
    Returns:
        Task ID or None if not found
    """
    # Pattern for ClickUp task URL: /t/TASK_ID
    pattern = r'/t/([a-zA-Z0-9-_]+)'
    match = re.search(pattern, url)
    if match:
        return match.group(1)
    
    return None


def extract_attachment_id_from_url(url: str) -> Optional[str]:
    """
    Extract attachment ID from ClickUp URL (if present).
    
    Note: ClickUp URLs might not always contain attachment_id directly.
    This function attempts to extract it if present in the URL.
    
    Args:
        url: ClickUp URL
        
    Returns:
        Attachment ID or None if not found
    """
    # Try to find attachment ID in URL parameters or path
    # This might need adjustment based on actual ClickUp URL structure
    patterns = [
        r'attachment[_-]?id=([a-zA-Z0-9-_]+)',
        r'/attachment/([a-zA-Z0-9-_]+)',
        r'attachment/([a-zA-Z0-9-_]+)',
    ]
    
    for pattern in patterns:
        match = re.search(pattern, url, re.IGNORECASE)
        if match:
            return match.group(1)
    
    return None


def extract_wiki_id_from_url(url: str) -> Optional[str]:
    """
    Extract wiki/doc ID from ClickUp URL.
    
    Supports formats:
    - https://app.clickup.com/WIKI_ID
    - https://app.clickup.com/doc/WIKI_ID
    - https://app.clickup.com/wiki/WIKI_ID
    
    Args:
        url: ClickUp wiki/doc URL
        
    Returns:
        Wiki/Doc ID or None if not found
    """
    # Patterns for ClickUp wiki/doc URLs
    patterns = [
        r'/doc/([a-zA-Z0-9-_]+)',
        r'/wiki/([a-zA-Z0-9-_]+)',
        r'/([a-zA-Z0-9]{8,})',  # Generic pattern for wiki/doc IDs (usually long alphanumeric)
    ]
    
    # First try specific patterns
    for pattern in patterns[:2]:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    
    # If no specific pattern matches, try to extract from path
    # ClickUp wiki URLs often have format: app.clickup.com/WIKI_ID
    parsed = urlparse(url)
    path_parts = [p for p in parsed.path.split('/') if p]
    
    # Wiki/doc IDs are usually long alphanumeric strings
    for part in path_parts:
        if len(part) >= 8 and re.match(r'^[a-zA-Z0-9-_]+$', part):
            # Check if it's not a common path segment
            if part not in ['t', 'doc', 'wiki', 'task', 'list', 'folder', 'space']:
                return part
    
    return None


def is_wiki_url(url: str) -> bool:
    """
    Check if URL is a ClickUp wiki/doc URL.
    
    Args:
        url: URL to check
        
    Returns:
        True if URL appears to be a wiki/doc URL
    """
    wiki_patterns = [
        r'/doc/',
        r'/wiki/',
        r'app\.clickup\.com/[a-zA-Z0-9]{8,}',  # Direct wiki ID in path
    ]
    
    for pattern in wiki_patterns:
        if re.search(pattern, url, re.IGNORECASE):
            return True
    
    return False


def get_clickup_api_token(user_id: Optional[int] = None, db: Optional[object] = None) -> Optional[str]:
    """
    Get ClickUp API token from database.
    
    Args:
        user_id: User ID to get token from database
        db: Database instance to query tokens from
    
    Returns:
        API token or None if not set or if user_id/db not provided
    """
    # Only use database, no fallback to environment variable
    if user_id is not None and db is not None:
        try:
            token = db.get_clickup_api_token(user_id)
            return token
        except Exception as e:
            print(f"Warning: Failed to get ClickUp API token from database: {e}")
            return None
    
    # Return None if user_id or db not provided
    return None


def get_workspaces_cache_ttl() -> int:
    """
    Get workspaces cache TTL in seconds from environment variable.
    
    Returns:
        Cache TTL in seconds (default: 3600 = 1 hour)
    """
    return int(os.getenv('CLICKUP_WORKSPACES_CACHE_TTL', '3600'))


def get_docs_cache_ttl() -> int:
    """
    Get docs cache TTL in seconds from environment variable.
    
    Returns:
        Cache TTL in seconds (default: 1800 = 30 minutes)
    """
    return int(os.getenv('CLICKUP_DOCS_CACHE_TTL', '1800'))


def _get_cache_key_hash(api_token: str) -> str:
    """
    Create a hash-like key from API token for cache.
    Uses SHA256 hash to ensure uniqueness per user's API token.
    This ensures that cached data from one user's token is never
    returned to another user with a different token.
    
    Args:
        api_token: ClickUp API token
        
    Returns:
        Hash string for cache key (unique per token)
    """
    # Use SHA256 for better collision resistance
    # Include a prefix to make it clear this is a token hash
    return f"token_{hashlib.sha256(api_token.encode()).hexdigest()}"


def get_clickup_headers(api_token: str) -> Dict[str, str]:
    """
    Get headers for ClickUp API requests.
    
    Args:
        api_token: ClickUp API token
        
    Returns:
        Dictionary with headers
    """
    return {
        'Authorization': api_token,
        'Content-Type': 'application/json'
    }


def list_tasks_with_attachments(api_token: str, list_id: Optional[str] = None, 
                                 space_id: Optional[str] = None,
                                 folder_id: Optional[str] = None,
                                 query: Optional[str] = None) -> Dict:
    """
    List tasks from ClickUp with their attachments.
    
    Args:
        api_token: ClickUp API token
        list_id: Optional list ID to filter tasks
        space_id: Optional space ID to filter tasks
        folder_id: Optional folder ID to filter tasks
        query: Optional search query
        
    Returns:
        Dictionary with 'success', 'tasks', 'error'
    """
    try:
        headers = get_clickup_headers(api_token)
        
        # Build URL based on what we have
        if list_id:
            url = f"{CLICKUP_API_BASE}/list/{list_id}/task"
        elif folder_id:
            url = f"{CLICKUP_API_BASE}/folder/{folder_id}/task"
        elif space_id:
            url = f"{CLICKUP_API_BASE}/space/{space_id}/task"
        else:
            # Get tasks from team (requires team_id)
            team_id = os.getenv('CLICKUP_TEAM_ID')
            if not team_id:
                return {
                    'success': False,
                    'tasks': [],
                    'error': 'Either list_id, folder_id, space_id, or CLICKUP_TEAM_ID must be provided'
                }
            url = f"{CLICKUP_API_BASE}/team/{team_id}/task"
        
        params = {
            'include_closed': 'true',
            'subtasks': 'true'
        }
        
        if query:
            params['name'] = query
        
        response = requests.get(url, headers=headers, params=params, timeout=30)
        response.raise_for_status()
        
        data = response.json()
        tasks = []
        
        for task in data.get('tasks', []):
            task_id = task.get('id')
            task_name = task.get('name', 'Unnamed Task')
            
            # Get attachments for this task
            attachments = task.get('attachments', [])
            
            for attachment in attachments:
                attachment_id = attachment.get('id')
                attachment_name = attachment.get('title') or attachment.get('filename', 'Unnamed File')
                attachment_type = attachment.get('type', '')
                attachment_size = attachment.get('size', 0)
                attachment_url = attachment.get('url', '')
                
                tasks.append({
                    'task_id': task_id,
                    'task_name': task_name,
                    'attachment_id': attachment_id,
                    'attachment_name': attachment_name,
                    'attachment_type': attachment_type,
                    'attachment_size': attachment_size,
                    'attachment_url': attachment_url,
                    'full_name': f"{task_name} - {attachment_name}"
                })
        
        return {
            'success': True,
            'tasks': tasks,
            'error': None
        }
        
    except requests.exceptions.RequestException as e:
        error_msg = f"Failed to list ClickUp tasks: {str(e)}"
        if hasattr(e, 'response') and e.response is not None:
            if e.response.status_code == 401:
                error_msg = "Invalid API token. Please check your CLICKUP_API_TOKEN."
            elif e.response.status_code == 403:
                error_msg = "Access denied. Please check your API token permissions."
            elif e.response.status_code == 404:
                error_msg = "List/Folder/Space not found."
        return {
            'success': False,
            'tasks': [],
            'error': error_msg
        }
    except Exception as e:
        return {
            'success': False,
            'tasks': [],
            'error': f"Error listing ClickUp tasks: {str(e)}"
        }


def get_task_attachments(api_token: str, task_id: str) -> Dict:
    """
    Get attachments for a specific task.
    
    Args:
        api_token: ClickUp API token
        task_id: ClickUp task ID
        
    Returns:
        Dictionary with 'success', 'attachments', 'error'
    """
    try:
        headers = get_clickup_headers(api_token)
        
        url = f"{CLICKUP_API_BASE}/task/{task_id}"
        response = requests.get(url, headers=headers, timeout=30)
        response.raise_for_status()
        
        task_data = response.json()
        task_name = task_data.get('name', 'Unnamed Task')
        attachments = task_data.get('attachments', [])
        
        attachment_list = []
        for attachment in attachments:
            attachment_id = attachment.get('id')
            attachment_name = attachment.get('title') or attachment.get('filename', 'Unnamed File')
            attachment_type = attachment.get('type', '')
            attachment_size = attachment.get('size', 0)
            attachment_url = attachment.get('url', '')
            
            attachment_list.append({
                'task_id': task_id,
                'task_name': task_name,
                'attachment_id': attachment_id,
                'attachment_name': attachment_name,
                'attachment_type': attachment_type,
                'attachment_size': attachment_size,
                'attachment_url': attachment_url,
                'full_name': f"{task_name} - {attachment_name}"
            })
        
        return {
            'success': True,
            'attachments': attachment_list,
            'error': None
        }
        
    except requests.exceptions.RequestException as e:
        error_msg = f"Failed to get task attachments: {str(e)}"
        if hasattr(e, 'response') and e.response is not None:
            if e.response.status_code == 401:
                error_msg = "Invalid API token. Please check your CLICKUP_API_TOKEN."
            elif e.response.status_code == 404:
                error_msg = "Task not found."
        return {
            'success': False,
            'attachments': [],
            'error': error_msg
        }
    except Exception as e:
        return {
            'success': False,
            'attachments': [],
            'error': f"Error getting task attachments: {str(e)}"
        }


def download_clickup_file(api_token: str, attachment_id: str, attachment_url: Optional[str] = None) -> Dict:
    """
    Download file from ClickUp attachment.
    
    Args:
        api_token: ClickUp API token
        attachment_id: ClickUp attachment ID
        attachment_url: Optional direct URL to the file
        
    Returns:
        Dictionary with 'success', 'content', 'filename', 'mime_type', 'error'
    """
    try:
        headers = get_clickup_headers(api_token)
        
        # If we have a direct URL, use it
        if attachment_url:
            # Remove authorization header for direct URLs (they might have their own auth)
            response = requests.get(attachment_url, headers={'Authorization': api_token}, timeout=60, stream=True)
        else:
            # Try to get attachment info first
            # Note: ClickUp API might not have a direct download endpoint
            # We'll need to use the attachment URL from the task
            return {
                'success': False,
                'content': None,
                'filename': None,
                'mime_type': None,
                'error': 'Attachment URL is required. Please provide attachment_url parameter.'
            }
        
        response.raise_for_status()
        
        # Get filename from Content-Disposition header or URL
        filename = 'clickup_file'
        content_disposition = response.headers.get('Content-Disposition', '')
        if content_disposition:
            # Extract filename from Content-Disposition: attachment; filename="file.pdf"
            import re
            match = re.search(r'filename="?([^"]+)"?', content_disposition)
            if match:
                filename = match.group(1)
        else:
            # Try to extract from URL
            parsed_url = urlparse(attachment_url)
            path_parts = parsed_url.path.split('/')
            if path_parts:
                potential_filename = path_parts[-1]
                if '.' in potential_filename:
                    filename = potential_filename
        
        # Get content type
        mime_type = response.headers.get('Content-Type', 'application/octet-stream')
        
        # Download content
        content = response.content
        
        # Determine if binary
        is_binary = not mime_type.startswith('text/') and mime_type not in [
            'application/json',
            'application/xml'
        ]
        
        return {
            'success': True,
            'content': content if is_binary else content.decode('utf-8', errors='replace'),
            'filename': filename,
            'mime_type': mime_type,
            'is_binary': is_binary,
            'error': None
        }
        
    except requests.exceptions.RequestException as e:
        error_msg = f"Failed to download ClickUp file: {str(e)}"
        if hasattr(e, 'response') and e.response is not None:
            if e.response.status_code == 401:
                error_msg = "Invalid API token. Please check your CLICKUP_API_TOKEN."
            elif e.response.status_code == 404:
                error_msg = "File not found."
        return {
            'success': False,
            'content': None,
            'filename': None,
            'mime_type': None,
            'error': error_msg
        }
    except Exception as e:
        return {
            'success': False,
            'content': None,
            'filename': None,
            'mime_type': None,
            'error': f"Error downloading ClickUp file: {str(e)}"
        }


def fetch_clickup_attachment(api_token: str, task_id: str, attachment_id: str) -> Dict:
    """
    Fetch ClickUp attachment by task ID and attachment ID.
    This is a convenience function that gets attachment info and downloads it.
    
    Args:
        api_token: ClickUp API token
        task_id: ClickUp task ID
        attachment_id: ClickUp attachment ID
        
    Returns:
        Dictionary with 'success', 'content', 'filename', 'mime_type', 'error'
    """
    try:
        # First, get task to find attachment URL
        headers = get_clickup_headers(api_token)
        url = f"{CLICKUP_API_BASE}/task/{task_id}"
        response = requests.get(url, headers=headers, timeout=30)
        response.raise_for_status()
        
        task_data = response.json()
        attachments = task_data.get('attachments', [])
        
        # Find the attachment we need
        attachment_url = None
        attachment_name = None
        for attachment in attachments:
            if attachment.get('id') == attachment_id:
                attachment_url = attachment.get('url')
                attachment_name = attachment.get('title') or attachment.get('filename', 'Unnamed File')
                break
        
        if not attachment_url:
            return {
                'success': False,
                'content': None,
                'filename': None,
                'mime_type': None,
                'error': f"Attachment {attachment_id} not found in task {task_id}"
            }
        
        # Download the file
        result = download_clickup_file(api_token, attachment_id, attachment_url)
        
        # Override filename if we have a better one
        if attachment_name and result.get('success'):
            result['filename'] = attachment_name
        
        return result
        
    except requests.exceptions.RequestException as e:
        error_msg = f"Failed to fetch ClickUp attachment: {str(e)}"
        if hasattr(e, 'response') and e.response is not None:
            if e.response.status_code == 401:
                error_msg = "Invalid API token. Please check your CLICKUP_API_TOKEN."
            elif e.response.status_code == 404:
                error_msg = "Task or attachment not found."
        return {
            'success': False,
            'content': None,
            'filename': None,
            'mime_type': None,
            'error': error_msg
        }
    except Exception as e:
        return {
            'success': False,
            'content': None,
            'filename': None,
            'mime_type': None,
            'error': f"Error fetching ClickUp attachment: {str(e)}"
        }


def fetch_clickup_from_url(api_token: str, url: str, attachment_id: Optional[str] = None, workspace_id: Optional[str] = None, page_ids: Optional[List[str]] = None) -> Dict:
    """
    Fetch ClickUp attachment(s) or wiki/doc from URL.
    If URL is a wiki/doc URL, fetches wiki content.
    Otherwise, fetches attachments from the task.
    If attachment_id is provided, fetches that specific attachment.
    Otherwise, fetches all attachments from the task.
    
    Args:
        api_token: ClickUp API token
        url: ClickUp task URL or wiki/doc URL
        attachment_id: Optional specific attachment ID to fetch
        workspace_id: Optional workspace/space ID (needed for doc URLs)
        page_ids: Optional list of page IDs to fetch for doc URLs. If None, fetches all pages.
        
    Returns:
        Dictionary with 'success', 'attachments' (list), 'error'
        Each attachment has: 'task_id', 'attachment_id', 'attachment_name', 'content', 'filename', 'mime_type'
        For wiki: returns separate attachments for each selected top-level page
    """
    try:
        # Check if URL is a wiki/doc URL
        if is_wiki_url(url):
            wiki_result = fetch_clickup_wiki_from_url(api_token, url, workspace_id, page_ids)
            if wiki_result['success']:
                # Convert wiki result to attachment format for consistency
                # Now wiki_result contains 'pages' list instead of single 'content'
                wiki_id = extract_wiki_id_from_url(url)
                pages = wiki_result.get('pages', [])
                
                print(f"DEBUG: fetch_clickup_from_url - wiki_result pages count: {len(pages)}")
                print(f"DEBUG: fetch_clickup_from_url - page_ids parameter: {page_ids}")
                
                attachments = []
                for page_file in pages:
                    filename = page_file.get('filename', 'page')  # Without .txt extension
                    page_name = page_file.get('page_name', 'Untitled Page')
                    print(f"DEBUG: Processing page file - filename: {filename}, page_name: {page_name}")
                    
                    attachments.append({
                        'task_id': None,  # Wiki doesn't have task_id
                        'attachment_id': page_file.get('page_id') or wiki_id,
                        'attachment_name': page_file.get('page_name', 'Untitled Page'),
                        'content': page_file.get('content', ''),
                        'filename': filename,
                        'mime_type': page_file.get('mime_type', 'text/plain'),
                        'is_binary': page_file.get('is_binary', False),
                        'is_wiki': True
                    })
                
                print(f"DEBUG: fetch_clickup_from_url - returning {len(attachments)} attachments")
                
                return {
                    'success': True,
                    'attachments': attachments,
                    'error': None
                }
            else:
                return {
                    'success': False,
                    'attachments': [],
                    'error': wiki_result['error']
                }
        
        # Extract task_id from URL
        task_id = extract_task_id_from_url(url)
        if not task_id:
            return {
                'success': False,
                'attachments': [],
                'error': 'Invalid ClickUp URL. Could not extract task ID. Expected format: https://app.clickup.com/t/TASK_ID'
            }
        
        # If specific attachment_id is provided, fetch just that one
        if attachment_id:
            fetch_result = fetch_clickup_attachment(api_token, task_id, attachment_id)
            if fetch_result['success']:
                return {
                    'success': True,
                    'attachments': [{
                        'task_id': task_id,
                        'attachment_id': attachment_id,
                        'attachment_name': fetch_result['filename'],
                        'content': fetch_result['content'],
                        'filename': fetch_result['filename'],
                        'mime_type': fetch_result.get('mime_type', ''),
                        'is_binary': fetch_result.get('is_binary', False)
                    }],
                    'error': None
                }
            else:
                return {
                    'success': False,
                    'attachments': [],
                    'error': fetch_result['error']
                }
        
        # Otherwise, get all attachments for the task
        attachments_result = get_task_attachments(api_token, task_id)
        if not attachments_result['success']:
            return {
                'success': False,
                'attachments': [],
                'error': attachments_result['error']
            }
        
        # Fetch content for each attachment
        fetched_attachments = []
        for attachment_info in attachments_result['attachments']:
            att_id = attachment_info['attachment_id']
            att_url = attachment_info.get('attachment_url')
            
            # Download the attachment
            download_result = download_clickup_file(api_token, att_id, att_url)
            
            if download_result['success']:
                fetched_attachments.append({
                    'task_id': task_id,
                    'attachment_id': att_id,
                    'attachment_name': attachment_info['attachment_name'],
                    'content': download_result['content'],
                    'filename': download_result['filename'],
                    'mime_type': download_result.get('mime_type', ''),
                    'is_binary': download_result.get('is_binary', False)
                })
        
        if not fetched_attachments:
            return {
                'success': False,
                'attachments': [],
                'error': 'No attachments found or failed to download attachments'
            }
        
        return {
            'success': True,
            'attachments': fetched_attachments,
            'error': None
        }
        
    except Exception as e:
        return {
            'success': False,
            'attachments': [],
            'error': f"Error fetching ClickUp from URL: {str(e)}"
        }


def list_workspaces(api_token: str) -> Dict:
    """
    List all available workspaces from ClickUp API.
    Uses caching to reduce API calls.
    
    Args:
        api_token: ClickUp API token
        
    Returns:
        Dictionary with 'success', 'workspaces', 'error'
    """
    # Check cache first
    cache_key = _get_cache_key_hash(api_token)
    cache_ttl = get_workspaces_cache_ttl()
    current_time = time.time()
    
    if cache_key in _workspaces_cache:
        cached_data = _workspaces_cache[cache_key]
        cache_age = current_time - cached_data['timestamp']
        
        if cache_age < cache_ttl:
            print(f"Using cached workspaces (age: {int(cache_age)}s, TTL: {cache_ttl}s)")
            return cached_data['data']
        else:
            # Cache expired, remove it
            del _workspaces_cache[cache_key]
            print(f"Workspaces cache expired (age: {int(cache_age)}s, TTL: {cache_ttl}s)")
    
    try:
        headers = get_clickup_headers(api_token)
        
        # Try v2 API first
        url = f"{CLICKUP_API_BASE}/team"
        
        # Log request details
        print("=" * 80)
        print("ClickUp API Request (v2):")
        print(f"URL: {url}")
        print(f"Headers: Authorization={'***' + api_token[-4:] if len(api_token) > 4 else '***'}, Content-Type={headers.get('Content-Type')}")
        print("-" * 80)
        
        response = requests.get(url, headers=headers, timeout=30)
        
        # Log response details
        print(f"Status Code: {response.status_code}")
        print(f"Response Headers: {dict(response.headers)}")
        print("-" * 80)
        
        try:
            data = response.json()
            print(f"Response JSON (full):")
            print(json.dumps(data, indent=2, ensure_ascii=False))
        except Exception as json_error:
            print(f"Response is not JSON. Text: {response.text[:500]}")
            print(f"JSON parse error: {json_error}")
        
        print("=" * 80)
        
        response.raise_for_status()
        
        data = response.json()
        teams = data.get('teams', [])
        
        # Log response structure
        print(f"Parsed teams count: {len(teams)}")
        if teams:
            print(f"First team structure: {list(teams[0].keys())}")
            print(f"First team example: id={teams[0].get('id')}, name={teams[0].get('name')}")
        else:
            print(f"Warning: ClickUp API returned no teams. Response keys: {list(data.keys())}")
        
        # In ClickUp API v2, "teams" array actually contains spaces
        # Each team object has id (space_id) and name (space_name)
        workspaces_list = []
        for team in teams:
            space_id = team.get('id')
            space_name = team.get('name', 'Unknown Space')
            
            if space_id:  # Only add if we have a valid ID
                workspaces_list.append({
                    'id': space_id,
                    'name': space_name,
                    'team_id': None,  # Not available in this response
                    'team_name': None,
                    'is_space': True  # Mark that this is actually a space
                })
        
        # If no workspaces found via v2, try v3
        if not workspaces_list:
            try:
                v3_url = f"{CLICKUP_API_V3_BASE}/workspaces"
                
                # Log v3 request
                print("=" * 80)
                print("ClickUp API Request (v3 - fallback):")
                print(f"URL: {v3_url}")
                print("-" * 80)
                
                v3_response = requests.get(v3_url, headers=headers, timeout=30)
                
                print(f"Status Code: {v3_response.status_code}")
                
                if v3_response.status_code == 200:
                    try:
                        v3_data = v3_response.json()
                        print(f"Response JSON (v3):")
                        print(json.dumps(v3_data, indent=2, ensure_ascii=False))
                        
                        v3_workspaces = v3_data.get('workspaces', []) or v3_data.get('data', [])
                        print(f"Parsed workspaces count: {len(v3_workspaces)}")
                        
                        for workspace in v3_workspaces:
                            workspace_id = workspace.get('id')
                            if workspace_id:  # Only add if we have a valid ID
                                workspaces_list.append({
                                    'id': workspace_id,
                                    'name': workspace.get('name', 'Unknown Workspace'),
                                    'team_id': None,
                                    'team_name': None
                                })
                    except Exception as json_error:
                        print(f"v3 Response is not JSON. Text: {v3_response.text[:500]}")
                        print(f"JSON parse error: {json_error}")
                else:
                    print(f"v3 Response Text: {v3_response.text[:500]}")
                
                print("=" * 80)
            except Exception as v3_error:
                print(f"Warning: ClickUp API v3 failed: {str(v3_error)}")
                import traceback
                traceback.print_exc()
        
        # If still no workspaces (spaces), provide more detailed error
        if not workspaces_list:
            # In API v2, teams array contains spaces directly
            if teams:
                error_msg = "Teams found but no valid space IDs. Please check the API response structure."
            else:
                error_msg = "No teams (spaces) found. Please check your ClickUp API token and ensure it has the correct permissions."
            
            return {
                'success': False,
                'workspaces': [],
                'error': error_msg
            }
        
        result = {
            'success': True,
            'workspaces': workspaces_list,
            'error': None
        }
        
        # Store in cache
        _workspaces_cache[cache_key] = {
            'data': result,
            'timestamp': time.time()
        }
        print(f"Cached workspaces list (TTL: {cache_ttl}s)")
        
        return result
        
    except requests.exceptions.RequestException as e:
        error_msg = f"Failed to list workspaces: {str(e)}"
        
        # Log detailed error information
        print("=" * 80)
        print("ClickUp API Error:")
        print(f"Exception type: {type(e).__name__}")
        print(f"Exception message: {str(e)}")
        
        if hasattr(e, 'response') and e.response is not None:
            print(f"Status Code: {e.response.status_code}")
            print(f"Response Headers: {dict(e.response.headers)}")
            
            response_text = ""
            try:
                response_text = e.response.text
                print(f"Response Text (full): {response_text}")
                
                # Try to parse as JSON
                try:
                    error_json = e.response.json()
                    print(f"Response JSON: {json.dumps(error_json, indent=2, ensure_ascii=False)}")
                except:
                    pass
            except:
                pass
            
            if e.response.status_code == 401:
                error_msg = "Invalid API token. Please check your CLICKUP_API_TOKEN. The token may be expired or incorrect."
            elif e.response.status_code == 403:
                error_msg = "Access denied. Please check your API token permissions. The token may not have access to list workspaces."
            else:
                error_msg = f"API request failed (status {e.response.status_code}): {str(e)}"
                if response_text:
                    error_msg += f" Response: {response_text[:200]}"
        else:
            print("No response object available")
        
        print("=" * 80)
        
        return {
            'success': False,
            'workspaces': [],
            'error': error_msg
        }
    except Exception as e:
        error_msg = f"Error listing workspaces: {str(e)}"
        print(f"ClickUp API unexpected error: {error_msg}")
        return {
            'success': False,
            'workspaces': [],
            'error': error_msg
        }


def list_docs(api_token: str, workspace_id: str, load_all: bool = True) -> Dict:
    """
    List all docs in a workspace. Loads all pages automatically with limit=100.
    Search is handled client-side.
    Uses caching to reduce API calls.
    
    According to ClickUp API documentation:
    - API v3: GET /api/v3/workspaces/{workspace_id}/docs
    - API v2: GET /api/v2/team/{team_id}/doc
    
    Note: workspace_id here is actually a space_id (team_id) from /api/v2/team.
    In ClickUp API v2, "team" = "workspace", so we use it as team_id for v2 API.
    
    Args:
        api_token: ClickUp API token
        workspace_id: ClickUp space/team ID (from /api/v2/team response)
        load_all: If True, load all pages automatically (default True)
        
    Returns:
        Dictionary with 'success', 'docs', 'error'
        docs contains all documents from all pages
    """
    # Check cache first
    cache_key = f"{_get_cache_key_hash(api_token)}:{workspace_id}"
    cache_ttl = get_docs_cache_ttl()
    current_time = time.time()
    
    if cache_key in _docs_cache:
        cached_data = _docs_cache[cache_key]
        cache_age = current_time - cached_data['timestamp']
        
        if cache_age < cache_ttl:
            print(f"Using cached docs for workspace {workspace_id} (age: {int(cache_age)}s, TTL: {cache_ttl}s)")
            return cached_data['data']
        else:
            # Cache expired, remove it
            del _docs_cache[cache_key]
            print(f"Docs cache expired for workspace {workspace_id} (age: {int(cache_age)}s, TTL: {cache_ttl}s)")
    
    try:
        headers = get_clickup_headers(api_token)
        all_docs = []
        
        # Try API v2 first
        url = f"{CLICKUP_API_BASE}/team/{workspace_id}/doc"
        print(f"ClickUp API Request: GET {url}")
        
        response = requests.get(url, headers=headers, params={}, timeout=30)
        
        # If v2 fails, try v3 with pagination using cursor
        if response.status_code != 200:
            print(f"API v2 failed with status {response.status_code}, trying v3...")
            url = f"{CLICKUP_API_V3_BASE}/workspaces/{workspace_id}/docs"
            
            # Load all pages with limit=100 using cursor-based pagination
            limit = 100
            cursor = None  # Start with None for first request
            page_count = 0
            previous_cursor = None  # Track previous cursor to detect loops
            
            while True:
                params = {
                    'limit': limit
                }
                
                # Add next_cursor to params if we have one from previous response
                if cursor:
                    params['next_cursor'] = cursor
                    print(f"Requesting page {page_count + 1} with next_cursor: {cursor}")
                else:
                    print(f"Requesting first page (no next_cursor)")
                
                print(f"Request params: {params}")
                page_response = requests.get(url, headers=headers, params=params, timeout=30)
                print(f"Request URL: {page_response.url}")
                page_response.raise_for_status()
                
                page_data = page_response.json()
                print(f"Response keys: {list(page_data.keys())}")
                page_docs = page_data.get('docs', []) or page_data.get('data', [])
                
                # Log first few doc IDs to check for duplicates
                if page_docs:
                    doc_ids = [doc.get('id') for doc in page_docs[:5]]
                    print(f"First 5 doc IDs on this page: {doc_ids}")
                
                all_docs.extend(page_docs)
                
                page_count += 1
                print(f"Loaded page {page_count}, docs on this page: {len(page_docs)}, total docs so far: {len(all_docs)}")
                
                # Get next_cursor from current response
                next_cursor = page_data.get('next_cursor', '')
                has_more = page_data.get('has_more', None)
                print(f"next_cursor from response: '{next_cursor}' (type: {type(next_cursor)})")
                print(f"has_more from response: {has_more}")
                
                # Also check for 'cursor' field
                if 'cursor' in page_data:
                    print(f"Response also has 'cursor' field: '{page_data.get('cursor')}'")
                
                # Check has_more flag if available
                if has_more is False:
                    print(f"has_more is False, no more pages. Total docs: {len(all_docs)}")
                    break
                
                # If next_cursor is empty string "", we're done - no more pages
                if next_cursor == '' or not next_cursor:
                    print(f"Reached end of pagination (next_cursor is empty), total docs: {len(all_docs)}")
                    break
                
                # Check if cursor hasn't changed (infinite loop protection)
                if cursor and next_cursor == cursor:
                    print(f"Warning: next_cursor is the same as current cursor, stopping to avoid infinite loop. Total docs: {len(all_docs)}")
                    break
                
                # Check if we got fewer docs than limit (indicates last page)
                if len(page_docs) < limit:
                    print(f"Got fewer docs than limit ({len(page_docs)} < {limit}), this is the last page. Total docs: {len(all_docs)}")
                    break
                
                # Set cursor for next iteration
                previous_cursor = cursor
                cursor = next_cursor
            
            docs_list = all_docs
        else:
            # API v2 returned all docs at once
            response.raise_for_status()
            data = response.json()
            docs_list = data.get('docs', []) or data.get('data', [])
        
        # Log response structure for debugging
        print(f"Total docs loaded: {len(docs_list)}")
        
        # Format docs for frontend
        formatted_docs = []
        for doc in docs_list:
            formatted_docs.append({
                'id': doc.get('id'),
                'name': doc.get('name') or doc.get('title', 'Untitled Doc'),
                'workspace_id': workspace_id,
                'created_at': doc.get('created_at') or doc.get('date_created'),
                'updated_at': doc.get('updated_at') or doc.get('date_updated')
            })
        
        result = {
            'success': True,
            'docs': formatted_docs,
            'error': None
        }
        
        # Store in cache only if successful
        if result['success']:
            _docs_cache[cache_key] = {
                'data': result,
                'timestamp': time.time()
            }
            print(f"Cached docs list for workspace {workspace_id} (TTL: {cache_ttl}s)")
        
        return result
        
    except requests.exceptions.RequestException as e:
        error_msg = f"Failed to list docs: {str(e)}"
        if hasattr(e, 'response') and e.response is not None:
            if e.response.status_code == 401:
                error_msg = "Invalid API token. Please check your CLICKUP_API_TOKEN."
            elif e.response.status_code == 404:
                error_msg = "Workspace not found or access denied."
            elif e.response.status_code == 403:
                error_msg = "Access denied. Please check your API token permissions."
        return {
            'success': False,
            'docs': [],
            'error': error_msg
        }
    except Exception as e:
        return {
            'success': False,
            'docs': [],
            'error': f"Error listing docs: {str(e)}"
        }


def get_workspace_id(api_token: str) -> Optional[str]:
    """
    Get the first workspace ID from ClickUp API.
    
    Args:
        api_token: ClickUp API token
        
    Returns:
        Workspace ID or None if not found
    """
    try:
        headers = get_clickup_headers(api_token)
        
        # Try to get workspaces using v2 API
        url = f"{CLICKUP_API_BASE}/team"
        response = requests.get(url, headers=headers, timeout=30)
        response.raise_for_status()
        
        data = response.json()
        teams = data.get('teams', [])
        if teams:
            # Get first workspace from first team
            team = teams[0]
            workspaces = team.get('workspaces', [])
            if workspaces:
                return workspaces[0].get('id')
            
            # Alternative: try to get workspace ID from team ID
            # Some API responses might have workspace_id directly in team
            team_id = team.get('id')
            if team_id:
                # Try to get workspaces using v3 API
                try:
                    v3_url = f"{CLICKUP_API_V3_BASE}/workspaces"
                    v3_response = requests.get(v3_url, headers=headers, timeout=30)
                    if v3_response.status_code == 200:
                        v3_data = v3_response.json()
                        workspaces_list = v3_data.get('workspaces', []) or v3_data.get('data', [])
                        if workspaces_list:
                            return workspaces_list[0].get('id')
                except:
                    pass
        
        return None
    except Exception as e:
        print(f"Error getting workspace ID: {str(e)}")
        return None


def _get_page_subpages_recursive(api_token: str, headers: Dict[str, str], workspace_id: str, doc_id: str, page_id: str, visited: Optional[set] = None, depth: int = 0) -> List[Dict]:
    """
    Recursively get all subpages for a given page.
    
    Args:
        api_token: ClickUp API token
        headers: Request headers
        workspace_id: ClickUp workspace ID
        doc_id: ClickUp doc ID
        page_id: Page ID to get subpages for
        visited: Set of visited page IDs to avoid infinite loops
        depth: Current recursion depth (for debugging)
        
    Returns:
        List of page dictionaries with id, name, title, and nested pages
    """
    if visited is None:
        visited = set()
    
    # Avoid infinite loops
    if page_id in visited:
        print(f"Warning: Page {page_id} already visited, skipping to avoid loop")
        return []
    
    visited.add(page_id)
    
    # Maximum depth protection
    if depth > 20:
        print(f"Warning: Maximum recursion depth reached for page {page_id}")
        return []
    
    subpages = []
    
    try:
        # Get subpages for this page
        subpages_url = f"{CLICKUP_API_V3_BASE}/workspaces/{workspace_id}/docs/{doc_id}/pages/{page_id}/pages"
        print(f"ClickUp API Request (depth {depth}): GET {subpages_url}")
        
        subpages_response = requests.get(subpages_url, headers=headers, timeout=30)
        
        if subpages_response.status_code == 200:
            subpages_data = subpages_response.json()
            
            # Handle different response formats
            if isinstance(subpages_data, list):
                subpages_list = subpages_data
            elif isinstance(subpages_data, dict):
                subpages_list = subpages_data.get('pages', []) or subpages_data.get('data', []) or subpages_data.get('children', [])
            else:
                subpages_list = []
            
            # Process each subpage
            for subpage in subpages_list:
                if isinstance(subpage, dict):
                    subpage_id = subpage.get('id')
                    subpage_name = subpage.get('name') or subpage.get('title', 'Untitled Page')
                else:
                    subpage_id = getattr(subpage, 'id', None)
                    subpage_name = getattr(subpage, 'name', None) or getattr(subpage, 'title', 'Untitled Page')
                
                if subpage_id:
                    # Recursively get subpages of this subpage
                    nested_subpages = _get_page_subpages_recursive(
                        api_token, headers, workspace_id, doc_id, subpage_id, visited, depth + 1
                    )
                    
                    subpages.append({
                        'id': subpage_id,
                        'name': subpage_name,
                        'title': subpage_name,
                        'pages': nested_subpages  # Nested subpages
                    })
        
        elif subpages_response.status_code == 404:
            # No subpages endpoint or page doesn't have subpages - this is normal
            pass
        else:
            print(f"Warning: Failed to fetch subpages for page {page_id}, status: {subpages_response.status_code}")
    
    except Exception as e:
        print(f"Warning: Error fetching subpages for page {page_id}: {str(e)}")
    
    return subpages


def list_doc_pages(api_token: str, workspace_id: str, doc_id: str) -> Dict:
    """
    List all pages in a ClickUp document.
    
    Args:
        api_token: ClickUp API token
        workspace_id: ClickUp workspace ID
        doc_id: ClickUp doc ID
        
    Returns:
        Dictionary with 'success', 'pages', 'error'
        pages contains list of page objects with id, name, title
    """
    try:
        headers = get_clickup_headers(api_token)
        
        # Get all pages for this doc
        pages_url = f"{CLICKUP_API_V3_BASE}/workspaces/{workspace_id}/docs/{doc_id}/pages"
        print(f"ClickUp API Request: GET {pages_url}")
        
        pages_response = requests.get(pages_url, headers=headers, timeout=30)
        pages_response.raise_for_status()
        
        pages_data = pages_response.json()
        
        # Handle different response formats
        if isinstance(pages_data, list):
            pages_list = pages_data
        elif isinstance(pages_data, dict):
            pages_list = pages_data.get('pages', []) or pages_data.get('data', [])
        else:
            pages_list = []
        
        # Format pages for frontend and recursively get subpages
        formatted_pages = []
        visited_pages = set()
        
        def process_page_with_subpages(page_dict, visited, depth=0):
            """Process a page and recursively get its subpages, building nested structure."""
            if isinstance(page_dict, dict):
                page_id = page_dict.get('id')
                page_name = page_dict.get('name') or page_dict.get('title', 'Untitled Page')
                # Check if API already returned pages in the response
                api_pages = page_dict.get('pages', [])
            else:
                page_id = getattr(page_dict, 'id', None)
                page_name = getattr(page_dict, 'name', None) or getattr(page_dict, 'title', 'Untitled Page')
                api_pages = getattr(page_dict, 'pages', [])
            
            if not page_id or page_id in visited:
                return None
            
            visited.add(page_id)
            
            # If API already returned pages, use them; otherwise fetch recursively
            if api_pages:
                # API already provided subpages in the response
                subpages = []
                for subpage in api_pages:
                    processed_subpage = process_page_with_subpages(subpage, visited, depth + 1)
                    if processed_subpage:
                        subpages.append(processed_subpage)
            else:
                # Need to fetch subpages via API
                subpages = _get_page_subpages_recursive(api_token, headers, workspace_id, doc_id, page_id, visited.copy(), depth)
            
            return {
                'id': page_id,
                'name': page_name,
                'title': page_name,
                'pages': subpages
            }
        
        def flatten_pages(pages):
            """Flatten only top-level pages, counting subpages but not including them in the list."""
            result = []
            for page in pages:
                if isinstance(page, dict):
                    page_id = page.get('id')
                    page_name = page.get('name') or page.get('title', 'Untitled Page')
                    nested_pages = page.get('pages', [])
                else:
                    page_id = getattr(page, 'id', None)
                    page_name = getattr(page, 'name', None) or getattr(page, 'title', 'Untitled Page')
                    nested_pages = getattr(page, 'pages', [])
                
                if page_id:
                    # Count direct subpages (first level only) - check pages property
                    subpages_count = len(nested_pages) if nested_pages else 0
                    result.append({
                        'id': page_id,
                        'name': page_name,
                        'title': page_name,
                        'subpages_count': subpages_count
                    })
                    # Do NOT recursively add nested pages - just show count
            
            return result
        
        # Process each top-level page and build nested structure
        for page in pages_list:
            processed_page = process_page_with_subpages(page, visited_pages)
            if processed_page:
                formatted_pages.append(processed_page)
        
        # Flatten for frontend display (but keep nested structure for content fetching)
        flattened_pages = flatten_pages(formatted_pages)
        
        # Debug: log page structure
        print(f"Total top-level pages: {len(formatted_pages)}")
        print(f"Total pages in list: {len(flattened_pages)}")
        for page in formatted_pages[:3]:  # Log first 3 pages
            subpages_count = len(page.get('pages', []))
            print(f"Page '{page.get('name')}' has {subpages_count} direct subpages")
        
        return {
            'success': True,
            'pages': flattened_pages,  # Return only top-level pages with subpages_count
            'pages_tree': formatted_pages,  # Also return tree structure for content fetching
            'error': None
        }
        
    except requests.exceptions.RequestException as e:
        error_msg = f"Failed to list doc pages: {str(e)}"
        if hasattr(e, 'response') and e.response is not None:
            if e.response.status_code == 401:
                error_msg = "Invalid API token. Please check your CLICKUP_API_TOKEN."
            elif e.response.status_code == 404:
                error_msg = "Doc not found or access denied."
            elif e.response.status_code == 403:
                error_msg = "Access denied. Please check your API token permissions."
        return {
            'success': False,
            'pages': [],
            'error': error_msg
        }
    except Exception as e:
        return {
            'success': False,
            'pages': [],
            'error': f"Error listing doc pages: {str(e)}"
        }


def _fetch_single_page_content(api_token: str, headers: Dict[str, str], workspace_id: str, doc_id: str, page_id: str, pages_structure: Optional[Dict[str, dict]] = None, visited: Optional[set] = None, depth: int = 0) -> str:
    """
    Fetch content from a single page and all its subpages recursively.
    Returns the full content as a single string.
    
    Args:
        api_token: ClickUp API token
        headers: Request headers
        workspace_id: ClickUp workspace ID
        doc_id: ClickUp doc ID
        page_id: Page ID to fetch content for
        pages_structure: Dictionary mapping page_id to page data with nested 'pages' structure
        visited: Set of visited page IDs to avoid infinite loops
        depth: Current recursion depth (for debugging)
        
    Returns:
        Content string with page name and content, including all subpages
    """
    if visited is None:
        visited = set()
    
    # Avoid infinite loops
    if page_id in visited:
        print(f"Warning: Page {page_id} already visited, skipping to avoid loop")
        return ''
    
    visited.add(page_id)
    
    # Maximum depth protection
    if depth > 20:
        print(f"Warning: Maximum recursion depth reached for page {page_id}")
        return ''
    
    content_parts = []
    
    # Fetch this page's content
    try:
        page_url = f"{CLICKUP_API_V3_BASE}/workspaces/{workspace_id}/docs/{doc_id}/pages/{page_id}"
        page_response = requests.get(page_url, headers=headers, timeout=30)
        
        if page_response.status_code == 200:
            page_data = page_response.json()
            
            # Handle different response formats
            if isinstance(page_data, dict):
                page_name = page_data.get('name') or page_data.get('title') or 'Untitled Page'
                page_content = page_data.get('content') or page_data.get('body') or page_data.get('text') or ''
            else:
                page_content = str(page_data) if page_data else ''
                page_name = 'Untitled Page'
            
            # Process content
            if isinstance(page_content, str):
                # If content is in HTML format, extract text
                if page_content.strip().startswith('<'):
                    # Basic HTML to text conversion
                    page_content = re.sub(r'<[^>]+>', '', page_content)
                    page_content = page_content.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>')
                
                # Add page name (title) with indentation based on nesting level
                if page_name:
                    heading_level = min(2 + depth, 6)  # Use ##, ###, ####, etc.
                    heading_prefix = '#' * heading_level
                    content_parts.append(f"{heading_prefix} {page_name}\n\n")
                
                # Add page content after the name
                if page_content.strip():
                    content_parts.append(page_content.strip())
                    content_parts.append('\n\n')
        else:
            print(f"Warning: Failed to fetch page {page_id}, status: {page_response.status_code}")
    except Exception as page_error:
        print(f"Warning: Error fetching page {page_id}: {str(page_error)}")
    
    # Recursively process subpages
    subpages_list = []
    
    if pages_structure and page_id in pages_structure:
        page_data_from_structure = pages_structure[page_id]
        subpages_list = page_data_from_structure.get('pages', [])
    
    # Process each subpage recursively
    for subpage in subpages_list:
        if isinstance(subpage, dict):
            subpage_id = subpage.get('id')
        else:
            subpage_id = getattr(subpage, 'id', None)
        
        if subpage_id:
            subpage_content = _fetch_single_page_content(
                api_token, headers, workspace_id, doc_id, subpage_id, 
                pages_structure, visited, depth + 1
            )
            if subpage_content:
                content_parts.append(subpage_content)
    
    return ''.join(content_parts)


def _fetch_page_content_recursive(api_token: str, headers: Dict[str, str], workspace_id: str, doc_id: str, page_id: str, page_ids: Optional[List[str]], pages_structure: Optional[Dict[str, dict]] = None, visited: Optional[set] = None, depth: int = 0, indent_level: int = 0) -> List[str]:
    """
    Recursively fetch content from a page and all its subpages.
    Uses pages_structure from the initial API call to avoid additional requests.
    
    Args:
        api_token: ClickUp API token
        headers: Request headers
        workspace_id: ClickUp workspace ID
        doc_id: ClickUp doc ID
        page_id: Page ID to fetch content for
        page_ids: Optional list of page IDs to include. If None, includes all.
        pages_structure: Dictionary mapping page_id to page data with nested 'pages' structure
        visited: Set of visited page IDs to avoid infinite loops
        depth: Current recursion depth (for debugging)
        indent_level: Indentation level for nested pages (for markdown formatting)
        
    Returns:
        List of content strings (each string is a page's content)
    """
    if visited is None:
        visited = set()
    
    # Avoid infinite loops
    if page_id in visited:
        print(f"Warning: Page {page_id} already visited, skipping to avoid loop")
        return []
    
    visited.add(page_id)
    
    # Maximum depth protection
    if depth > 20:
        print(f"Warning: Maximum recursion depth reached for page {page_id}")
        return []
    
    content_parts = []
    
    # Check if this page should be included
    # If page_ids is None, include all pages
    # If page_ids is specified, include this page if it's in the list
    # Also always check subpages - they might be selected even if parent is not
    should_include_page = (page_ids is None) or (page_id in page_ids)
    
    if should_include_page:
        # Fetch this page's content
        try:
            page_url = f"{CLICKUP_API_V3_BASE}/workspaces/{workspace_id}/docs/{doc_id}/pages/{page_id}"
            page_response = requests.get(page_url, headers=headers, timeout=30)
            
            if page_response.status_code == 200:
                page_data = page_response.json()
                
                # Handle different response formats
                # Each page has: name (title) and content - both need to be saved
                if isinstance(page_data, dict):
                    # Get page name (title) and content
                    page_name = page_data.get('name') or page_data.get('title') or 'Untitled Page'
                    page_content = page_data.get('content') or page_data.get('body') or page_data.get('text') or ''
                else:
                    page_content = str(page_data) if page_data else ''
                    page_name = 'Untitled Page'
                
                # Process content
                if isinstance(page_content, str):
                    # If content is in HTML format, extract text
                    if page_content.strip().startswith('<'):
                        # Basic HTML to text conversion
                        page_content = re.sub(r'<[^>]+>', '', page_content)
                        page_content = page_content.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>')
                    
                    # Add page name (title) with indentation based on nesting level
                    # This ensures each page's name is preserved in the merged content file
                    if page_name:
                        heading_level = min(2 + indent_level, 6)  # Use ##, ###, ####, etc.
                        heading_prefix = '#' * heading_level
                        content_parts.append(f"{heading_prefix} {page_name}\n\n")
                    
                    # Add page content after the name
                    # Format: ## Page Name\n\nPage Content\n\n
                    if page_content.strip():
                        content_parts.append(page_content.strip())
                        content_parts.append('\n\n')
            else:
                print(f"Warning: Failed to fetch page {page_id}, status: {page_response.status_code}")
        except Exception as page_error:
            print(f"Warning: Error fetching page {page_id}: {str(page_error)}")
    
    # Recursively process subpages from the structure we already have
    # No need to make additional API requests - use pages_structure from initial call
    # The structure comes from /docs/{doc_id}/pages which includes nested 'pages' field
    subpages_list = []
    
    if pages_structure and page_id in pages_structure:
        # Get subpages from the structure (field 'pages' in the JSON response)
        page_data_from_structure = pages_structure[page_id]
        subpages_list = page_data_from_structure.get('pages', [])
    
    # Process each subpage recursively
    # Always check subpages - if parent is selected, include all subpages
    # If parent is not selected but subpage is, we still need to fetch it
    for subpage in subpages_list:
        if isinstance(subpage, dict):
            subpage_id = subpage.get('id')
        else:
            subpage_id = getattr(subpage, 'id', None)
        
        if subpage_id:
            # If parent page is selected, automatically include ALL subpages recursively
            # This ensures that when a page is selected, all its nested content is saved
            if should_include_page:
                # Parent is selected - recursively include ALL subpages (pass None to include all)
                # This means all nested subpages will be loaded regardless of selection
                subpage_content = _fetch_page_content_recursive(
                    api_token, headers, workspace_id, doc_id, subpage_id, 
                    None, pages_structure, visited, depth + 1, indent_level + 1
                )
            else:
                # Parent not selected - check if this subpage is explicitly selected
                # If subpage is selected, recursively include all its nested subpages too
                if page_ids and subpage_id in page_ids:
                    # Subpage is selected - recursively include all its nested subpages
                    subpage_content = _fetch_page_content_recursive(
                        api_token, headers, workspace_id, doc_id, subpage_id, 
                        None, pages_structure, visited, depth + 1, indent_level + 1
                    )
                else:
                    # Subpage not selected - only check if any nested subpages are selected
                    subpage_content = _fetch_page_content_recursive(
                        api_token, headers, workspace_id, doc_id, subpage_id, 
                        page_ids, pages_structure, visited, depth + 1, indent_level + 1
                    )
            content_parts.extend(subpage_content)
    
    return content_parts


def fetch_clickup_doc_v3(api_token: str, workspace_id: str, doc_id: str, page_ids: Optional[List[str]] = None) -> Dict:
    """
    Fetch ClickUp doc content using API v3.
    Returns separate files for each selected top-level page.
    
    Args:
        api_token: ClickUp API token
        workspace_id: ClickUp workspace ID
        doc_id: ClickUp doc ID
        page_ids: Optional list of page IDs to fetch. If None, fetches all pages.
        
    Returns:
        Dictionary with 'success', 'pages' (list of page files), 'title', 'error'
        Each page file has: 'page_id', 'page_name', 'content', 'filename', 'mime_type'
    """
    try:
        headers = get_clickup_headers(api_token)
        
        # First, get doc metadata
        url = f"{CLICKUP_API_V3_BASE}/workspaces/{workspace_id}/docs/{doc_id}"
        print(f"ClickUp API Request: GET {url}")
        response = requests.get(url, headers=headers, timeout=30)
        response.raise_for_status()
        
        doc_data = response.json()
        print(f"ClickUp doc metadata response type: {type(doc_data)}, keys: {list(doc_data.keys()) if isinstance(doc_data, dict) else 'N/A'}")
        
        # Handle different response formats
        if isinstance(doc_data, dict):
            doc_title = doc_data.get('name') or doc_data.get('title') or 'Untitled Doc'
        else:
            doc_title = 'Untitled Doc'
        
        # Get all pages for this doc
        pages_url = f"{CLICKUP_API_V3_BASE}/workspaces/{workspace_id}/docs/{doc_id}/pages"
        print(f"ClickUp API Request: GET {pages_url}")
        
        pages = []
        try:
            pages_response = requests.get(pages_url, headers=headers, timeout=30)
            pages_response.raise_for_status()
            
            pages_data = pages_response.json()
            
            # Handle different response formats
            # API might return a list directly or a dict with 'pages' or 'data' key
            if isinstance(pages_data, list):
                pages = pages_data
            elif isinstance(pages_data, dict):
                pages = pages_data.get('pages', []) or pages_data.get('data', [])
            else:
                print(f"Warning: Unexpected pages_data type: {type(pages_data)}")
                pages = []
            
            # Log for debugging
            print(f"ClickUp doc pages response type: {type(pages_data)}, pages count: {len(pages)}")
        except requests.exceptions.RequestException as pages_error:
            print(f"Warning: Failed to fetch pages: {str(pages_error)}")
            # Continue without pages - will try to get content directly from doc
            pages = []
        
        # Build a flat structure mapping page_id -> page_data for quick lookup
        # This allows us to recursively traverse the structure without additional API calls
        def build_pages_structure(pages_list, result_dict=None):
            """Recursively build a dictionary mapping page_id to page data with nested pages."""
            if result_dict is None:
                result_dict = {}
            
            for page in pages_list:
                if isinstance(page, dict):
                    page_id = page.get('id')
                    nested_pages = page.get('pages', [])
                else:
                    page_id = getattr(page, 'id', None)
                    nested_pages = getattr(page, 'pages', [])
                
                if page_id:
                    result_dict[page_id] = page
                    # Recursively process nested pages
                    if nested_pages:
                        build_pages_structure(nested_pages, result_dict)
            
            return result_dict
        
        # Build pages structure from the single API response
        pages_structure = build_pages_structure(pages)
        
        print(f"DEBUG: fetch_clickup_doc_v3 - total top-level pages: {len(pages)}")
        print(f"DEBUG: fetch_clickup_doc_v3 - page_ids parameter: {page_ids}")
        print(f"DEBUG: fetch_clickup_doc_v3 - doc_title: {doc_title}")
        
        # Fetch content for each selected top-level page separately
        page_files = []
        
        # Filter pages: only process top-level pages that are selected (or all if page_ids is None)
        for page in pages:
            # Handle both dict and direct page objects
            if isinstance(page, dict):
                page_id = page.get('id')
                page_name = page.get('name') or page.get('title', 'Untitled Page')
            else:
                # If page is not a dict, try to get id attribute
                page_id = getattr(page, 'id', None)
                page_name = getattr(page, 'name', None) or getattr(page, 'title', 'Untitled Page')
            
            if not page_id:
                continue
            
            # If page_ids is specified, only process selected pages
            # If page_ids is None, process all pages
            if page_ids is not None and page_id not in page_ids:
                print(f"DEBUG: Skipping page {page_id} ({page_name}) - not in page_ids")
                continue
            
            print(f"DEBUG: Processing page {page_id} ({page_name})")
            
            # Fetch content for this page and all its subpages recursively
            # Each top-level page becomes a separate file
            page_content = _fetch_single_page_content(
                api_token, headers, workspace_id, doc_id, page_id, pages_structure, set(), depth=0
            )
            
            print(f"DEBUG: Page {page_id} content length: {len(page_content)}")
            
            if page_content.strip():
                # Create filename from doc title and page name: "Doc Title - Page Name"
                # Sanitize both names
                safe_doc_title = re.sub(r'[^\w\s-]', '', doc_title).strip()
                safe_doc_title = re.sub(r'[-\s]+', '-', safe_doc_title)
                if not safe_doc_title:
                    safe_doc_title = 'Untitled-Doc'
                
                safe_page_name = re.sub(r'[^\w\s-]', '', page_name).strip()
                safe_page_name = re.sub(r'[-\s]+', '-', safe_page_name)
                if not safe_page_name:
                    safe_page_name = f"Page-{page_id[:8]}"
                
                # Combine: "Doc Title - Page Name" (without .txt extension)
                filename = f"{safe_doc_title} - {safe_page_name}"
                
                print(f"DEBUG: Created page file - filename: {filename}, page_id: {page_id}")
                
                page_files.append({
                    'page_id': page_id,
                    'page_name': page_name,
                    'content': page_content.strip(),
                    'filename': filename,
                    'mime_type': 'text/plain',
                    'is_binary': False
                })
        
        # If no pages found, try to get content directly from doc
        if not page_files:
            if isinstance(doc_data, dict):
                full_content = doc_data.get('content') or doc_data.get('body') or doc_data.get('text') or ''
            else:
                full_content = str(doc_data) if doc_data else ''
            
            if isinstance(full_content, str) and full_content.strip().startswith('<'):
                full_content = re.sub(r'<[^>]+>', '', full_content)
                full_content = full_content.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>')
            full_content = full_content.strip() if isinstance(full_content, str) else str(full_content).strip()
            
            if full_content:
                page_files.append({
                    'page_id': None,
                    'page_name': doc_title,
                    'content': full_content,
                    'filename': doc_title,  # Without .txt extension
                    'mime_type': 'text/plain',
                    'is_binary': False
                })
        
        print(f"DEBUG: fetch_clickup_doc_v3 - total page_files created: {len(page_files)}")
        
        if not page_files:
            return {
                'success': False,
                'pages': [],
                'title': doc_title,
                'error': 'No content found'
            }
        
        return {
            'success': True,
            'pages': page_files,
            'title': doc_title,
            'error': None
        }
        
    except requests.exceptions.RequestException as e:
        error_msg = f"Failed to fetch ClickUp doc: {str(e)}"
        if hasattr(e, 'response') and e.response is not None:
            if e.response.status_code == 401:
                error_msg = "Invalid API token. Please check your CLICKUP_API_TOKEN."
            elif e.response.status_code == 404:
                error_msg = "Doc not found or access denied."
            elif e.response.status_code == 403:
                error_msg = "Access denied. Please check your API token permissions."
        return {
            'success': False,
            'pages': [],
            'title': None,
            'error': error_msg
        }
    except Exception as e:
        return {
            'success': False,
            'pages': [],
            'title': None,
            'error': f"Error fetching ClickUp doc: {str(e)}"
        }


def fetch_clickup_wiki_from_url(api_token: str, url: str, workspace_id: Optional[str] = None, page_ids: Optional[List[str]] = None) -> Dict:
    """
    Fetch ClickUp wiki/doc content from URL using API v3.
    Returns separate files for each selected top-level page.
    
    Args:
        api_token: ClickUp API token
        url: ClickUp wiki/doc URL
        workspace_id: Optional workspace/space ID. If not provided, will try to get from API or env.
        page_ids: Optional list of page IDs to fetch. If None, fetches all pages.
        
    Returns:
        Dictionary with 'success', 'pages' (list of page files), 'title', 'error'
        Each page file has: 'page_id', 'page_name', 'content', 'filename', 'mime_type'
    """
    try:
        # Extract doc ID from URL
        doc_id = extract_wiki_id_from_url(url)
        if not doc_id:
            return {
                'success': False,
                'pages': [],
                'title': None,
                'error': 'Invalid ClickUp doc URL. Could not extract doc ID. Expected format: https://app.clickup.com/doc/DOC_ID or https://app.clickup.com/DOC_ID'
            }
        
        # Get workspace ID if not provided
        if not workspace_id:
            workspace_id = get_workspace_id(api_token)
            if not workspace_id:
                # Try to get from environment variable as fallback
                workspace_id = os.getenv('CLICKUP_WORKSPACE_ID')
                if not workspace_id:
                    return {
                        'success': False,
                        'pages': [],
                        'title': None,
                        'error': 'Could not determine workspace ID. Please provide workspace_id or set CLICKUP_WORKSPACE_ID in .env file.'
                    }
        
        # Fetch doc content using API v3 (now returns list of pages)
        return fetch_clickup_doc_v3(api_token, workspace_id, doc_id, page_ids)
        
    except Exception as e:
        return {
            'success': False,
            'pages': [],
            'title': None,
            'error': f"Error fetching ClickUp doc from URL: {str(e)}"
        }

