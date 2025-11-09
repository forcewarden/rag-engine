"""
Google Docs and Drive API integration for fetching document content.
Supports OAuth 2.0 authentication for accessing private documents.
"""

import os
import re
import json
from datetime import datetime, timezone
from typing import Dict, Optional, List
from urllib.parse import urlparse, parse_qs

from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError


# Google OAuth 2.0 scopes
SCOPES = [
    'https://www.googleapis.com/auth/documents.readonly',
    'https://www.googleapis.com/auth/drive.readonly'
]


def extract_document_id_from_url(url: str) -> Optional[str]:
    """
    Extract document ID from Google Docs/Drive URL.
    
    Supports formats:
    - https://docs.google.com/document/d/DOCUMENT_ID/edit
    - https://docs.google.com/spreadsheets/d/SPREADSHEET_ID/edit
    - https://docs.google.com/presentation/d/PRESENTATION_ID/edit
    - https://drive.google.com/file/d/FILE_ID/view
    
    Args:
        url: Google Docs/Drive URL
        
    Returns:
        Document ID or None if not found
    """
    patterns = [
        r'/document/d/([a-zA-Z0-9-_]+)',
        r'/spreadsheets/d/([a-zA-Z0-9-_]+)',
        r'/presentation/d/([a-zA-Z0-9-_]+)',
        r'/file/d/([a-zA-Z0-9-_]+)',
        r'id=([a-zA-Z0-9-_]+)',
    ]
    
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    
    return None


def get_credentials_from_token_data(token_data: Dict) -> Optional[Credentials]:
    """
    Create Credentials object from token data stored in database.
    
    Args:
        token_data: Dictionary with token information from database
        
    Returns:
        Credentials object or None if invalid
    """
    if not token_data or not token_data.get('access_token'):
        return None
    
    try:
        creds = Credentials(
            token=token_data.get('access_token'),
            refresh_token=token_data.get('refresh_token'),
            token_uri=token_data.get('token_uri') or 'https://oauth2.googleapis.com/token',
            client_id=token_data.get('client_id'),
            client_secret=token_data.get('client_secret'),
            scopes=token_data.get('scopes', ',').split(',') if token_data.get('scopes') else SCOPES
        )
        
        # Check if token is expired and refresh if needed
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
        
        return creds
    except Exception as e:
        print(f"Error creating credentials: {str(e)}")
        return None


def fetch_google_doc_content(document_id: str, credentials: Credentials) -> Dict:
    """
    Fetch content from Google Docs document.
    
    Args:
        document_id: Google Docs document ID
        credentials: OAuth credentials
        
    Returns:
        Dictionary with 'success', 'content', 'title', 'error'
    """
    try:
        service = build('docs', 'v1', credentials=credentials)
        doc = service.documents().get(documentId=document_id).execute()
        
        title = doc.get('title', 'Untitled Document')
        
        # Extract text content from document structure
        content_parts = []
        for element in doc.get('body', {}).get('content', []):
            if 'paragraph' in element:
                para = element['paragraph']
                para_text = []
                for elem in para.get('elements', []):
                    if 'textRun' in elem:
                        para_text.append(elem['textRun'].get('content', ''))
                if para_text:
                    content_parts.append(''.join(para_text))
            elif 'table' in element:
                # Handle tables - convert to text
                table = element['table']
                for row in table.get('tableRows', []):
                    row_text = []
                    for cell in row.get('tableCells', []):
                        cell_text = []
                        for content in cell.get('content', []):
                            if 'paragraph' in content:
                                for elem in content['paragraph'].get('elements', []):
                                    if 'textRun' in elem:
                                        cell_text.append(elem['textRun'].get('content', ''))
                        if cell_text:
                            row_text.append(' '.join(cell_text))
                    if row_text:
                        content_parts.append(' | '.join(row_text))
        
        content = '\n\n'.join(content_parts)
        
        return {
            'success': True,
            'content': content,
            'title': title,
            'mime_type': 'application/vnd.google-apps.document',
            'original_filename': None,  # Docs don't have original filename
            'error': None
        }
        
    except HttpError as e:
        error_msg = f"Failed to fetch Google Doc: {str(e)}"
        if e.resp.status == 404:
            error_msg = "Document not found or access denied"
        elif e.resp.status == 403:
            error_msg = "Access denied. Please check document permissions."
        return {
            'success': False,
            'content': None,
            'title': None,
            'mime_type': None,
            'error': error_msg
        }
    except Exception as e:
        return {
            'success': False,
            'content': None,
            'title': None,
            'mime_type': None,
            'error': f"Error fetching Google Doc: {str(e)}"
        }


def fetch_drive_file_content(file_id: str, credentials: Credentials, mime_type: Optional[str] = None) -> Dict:
    """
    Fetch content from Google Drive file.
    Handles different file types: Docs, Sheets, Slides, PDF, Word, etc.
    
    Args:
        file_id: Google Drive file ID
        credentials: OAuth credentials
        mime_type: Optional MIME type of the file
        
    Returns:
        Dictionary with 'success', 'content', 'title', 'mime_type', 'error'
    """
    try:
        drive_service = build('drive', 'v3', credentials=credentials)
        
        # Get file metadata
        file_metadata = drive_service.files().get(
            fileId=file_id,
            fields='id,name,mimeType,exportLinks'
        ).execute()
        
        file_name = file_metadata.get('name', 'Untitled')
        detected_mime_type = mime_type or file_metadata.get('mimeType', '')
        
        # Store original filename for proper extension handling
        original_filename = file_name
        
        # Handle Google Workspace files (Docs, Sheets, Slides)
        if detected_mime_type == 'application/vnd.google-apps.document':
            # Export as DOCX (binary format) for proper file compatibility
            try:
                request = drive_service.files().export_media(
                    fileId=file_id, 
                    mimeType='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
                )
                content = request.execute()
                
                return {
                    'success': True,
                    'content': content,  # Keep as bytes for DOCX
                    'title': file_name,
                    'mime_type': detected_mime_type,
                    'original_filename': original_filename,
                    'is_binary': True,  # DOCX is a binary format
                    'error': None
                }
            except Exception as e:
                return {
                    'success': False,
                    'content': None,
                    'title': file_name,
                    'mime_type': detected_mime_type,
                    'error': f"Failed to export Google Doc as DOCX: {str(e)}"
                }
        
        elif detected_mime_type == 'application/vnd.google-apps.spreadsheet':
            # Export as CSV
            try:
                request = drive_service.files().export_media(fileId=file_id, mimeType='text/csv')
                content = request.execute()
                if isinstance(content, bytes):
                    content = content.decode('utf-8', errors='replace')
                
                return {
                    'success': True,
                    'content': content,
                    'title': file_name,
                    'mime_type': detected_mime_type,
                    'original_filename': original_filename,
                    'error': None
                }
            except Exception as e:
                return {
                    'success': False,
                    'content': None,
                    'title': file_name,
                    'mime_type': detected_mime_type,
                    'error': f"Failed to export spreadsheet: {str(e)}"
                }
        
        elif detected_mime_type == 'application/vnd.google-apps.presentation':
            # Export as plain text (limited)
            try:
                request = drive_service.files().export_media(fileId=file_id, mimeType='text/plain')
                content = request.execute()
                if isinstance(content, bytes):
                    content = content.decode('utf-8', errors='replace')
                
                return {
                    'success': True,
                    'content': content,
                    'title': file_name,
                    'mime_type': detected_mime_type,
                    'original_filename': original_filename,
                    'error': None
                }
            except Exception as e:
                return {
                    'success': False,
                    'content': None,
                    'title': file_name,
                    'mime_type': detected_mime_type,
                    'error': f"Failed to export presentation: {str(e)}"
                }
        
        else:
            # Regular file - download directly
            try:
                request = drive_service.files().get_media(fileId=file_id)
                content = request.execute()
                
                # Try to decode as text if it's a text file
                if detected_mime_type.startswith('text/'):
                    if isinstance(content, bytes):
                        content = content.decode('utf-8', errors='replace')
                    
                    return {
                        'success': True,
                        'content': content,
                        'title': file_name,
                        'mime_type': detected_mime_type,
                        'original_filename': original_filename,
                        'is_binary': False,
                        'error': None
                    }
                else:
                    # Binary file - return as bytes (don't decode!)
                    return {
                        'success': True,
                        'content': content,  # Keep as bytes for binary files
                        'title': file_name,
                        'mime_type': detected_mime_type,
                        'original_filename': original_filename,
                        'is_binary': True,
                        'error': None
                    }
            except Exception as e:
                return {
                    'success': False,
                    'content': None,
                    'title': file_name,
                    'mime_type': detected_mime_type,
                    'error': f"Failed to download file: {str(e)}"
                }
        
    except HttpError as e:
        error_msg = f"Failed to fetch Drive file: {str(e)}"
        if e.resp.status == 404:
            error_msg = "File not found or access denied"
        elif e.resp.status == 403:
            error_msg = "Access denied. Please check file permissions."
        return {
            'success': False,
            'content': None,
            'title': None,
            'mime_type': None,
            'error': error_msg
        }
    except Exception as e:
        return {
            'success': False,
            'content': None,
            'title': None,
            'mime_type': None,
            'error': f"Error fetching Drive file: {str(e)}"
        }


def list_drive_files(credentials: Credentials, query: Optional[str] = None, max_results: int = 100) -> Dict:
    """
    List files from Google Drive.
    
    Args:
        credentials: OAuth credentials
        query: Optional search query (e.g., "mimeType='application/vnd.google-apps.document'")
        max_results: Maximum number of results
        
    Returns:
        Dictionary with 'success', 'files', 'error'
    """
    try:
        drive_service = build('drive', 'v3', credentials=credentials)
        
        # Build query
        q = "trashed=false"
        if query:
            q += f" and {query}"
        
        # List files
        results = drive_service.files().list(
            q=q,
            pageSize=max_results,
            fields='nextPageToken, files(id, name, mimeType, modifiedTime, size)'
        ).execute()
        
        files = []
        for item in results.get('files', []):
            files.append({
                'id': item['id'],
                'name': item['name'],
                'mime_type': item.get('mimeType', ''),
                'modified_time': item.get('modifiedTime', ''),
                'size': item.get('size', '0')
            })
        
        return {
            'success': True,
            'files': files,
            'error': None
        }
        
    except HttpError as e:
        error_msg = f"Failed to list Drive files: {str(e)}"
        if e.resp.status == 403:
            error_msg = "Access denied. Please check Drive permissions."
        return {
            'success': False,
            'files': [],
            'error': error_msg
        }
    except Exception as e:
        return {
            'success': False,
            'files': [],
            'error': f"Error listing Drive files: {str(e)}"
        }


def detect_file_extension_from_mime_type(mime_type: str) -> str:
    """
    Detect file extension from MIME type.
    
    Args:
        mime_type: MIME type string
        
    Returns:
        File extension with dot (e.g., '.txt', '.pdf')
    """
    mime_to_ext = {
        'application/vnd.google-apps.document': '.docx',
        'application/vnd.google-apps.spreadsheet': '.csv',
        'application/vnd.google-apps.presentation': '.txt',
        'application/pdf': '.pdf',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document': '.docx',
        'application/msword': '.doc',
        'text/plain': '.txt',
        'text/html': '.html',
        'text/markdown': '.md',
    }
    
    return mime_to_ext.get(mime_type, '.txt')


def generate_filename_from_title(title: str, mime_type: str, original_filename: Optional[str] = None) -> str:
    """
    Generate a safe filename from title, checking if extension already exists.
    
    Args:
        title: File title/name
        mime_type: MIME type of the file
        original_filename: Original filename from Google Drive (if available)
        
    Returns:
        Safe filename with proper extension
    """
    import os
    
    # If we have original filename, try to extract extension from it
    if original_filename:
        _, ext = os.path.splitext(original_filename)
        if ext and len(ext) > 1:  # Valid extension found
            # Use original extension
            base_name = os.path.splitext(original_filename)[0]
            # Sanitize base name
            safe_name = base_name[:50] if len(base_name) > 50 else base_name
            safe_name = safe_name.replace('/', '_').replace('\\', '_').replace(':', '_')
            return f"{safe_name}{ext}"
    
    # Otherwise, use title and add extension from MIME type
    file_extension = detect_file_extension_from_mime_type(mime_type)
    
    # Check if title already has an extension
    if title:
        _, existing_ext = os.path.splitext(title)
        if existing_ext and len(existing_ext) > 1:
            # Title already has extension, use it
            safe_title = title[:50] if len(title) > 50 else title
            safe_title = safe_title.replace('/', '_').replace('\\', '_').replace(':', '_')
            return safe_title
    
    # No extension in title, add one from MIME type
    safe_title = title[:50] if title else "google_file"
    safe_title = safe_title.replace('/', '_').replace('\\', '_').replace(':', '_')
    return f"{safe_title}{file_extension}"


def fetch_google_doc_from_url(url: str, credentials: Credentials) -> Dict:
    """
    Fetch Google Doc/Drive file from URL.
    
    Args:
        url: Google Docs/Drive URL
        credentials: OAuth credentials
        
    Returns:
        Dictionary with 'success', 'content', 'title', 'mime_type', 'error'
    """
    document_id = extract_document_id_from_url(url)
    
    if not document_id:
        return {
            'success': False,
            'content': None,
            'title': None,
            'mime_type': None,
            'error': 'Invalid Google Docs/Drive URL. Could not extract document ID.'
        }
    
    # Try to determine if it's a Docs, Sheets, or regular Drive file
    # Use fetch_drive_file_content for all cases as it now properly exports Google Docs as DOCX
    if 'document/d' in url or 'spreadsheets/d' in url or 'presentation/d' in url or 'file/d' in url:
        return fetch_drive_file_content(document_id, credentials)
    else:
        # Try Drive file first (which handles Google Docs as DOCX)
        result = fetch_drive_file_content(document_id, credentials)
        if not result['success']:
            # Fallback to text export if Drive export fails
            result = fetch_google_doc_content(document_id, credentials)
        return result

