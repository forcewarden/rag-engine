#!/usr/bin/env python3
"""
Vertex AI RAG Chat Web Application
Flask web interface for communicating with Google Vertex AI RAG corpora.
"""

import os
import sys
import json
import secrets
import hashlib
from typing import Optional, Dict, Tuple
from flask import Flask, render_template, request, jsonify, redirect, session, url_for
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from dotenv import load_dotenv
from rag_client import RAGClient
from url_fetcher import fetch_url_content
from google_docs_fetcher import (
    get_credentials_from_token_data,
    fetch_google_doc_from_url,
    fetch_drive_file_content,
    list_drive_files,
    detect_file_extension_from_mime_type,
    generate_filename_from_title,
    SCOPES
)
from clickup_fetcher import (
    list_doc_pages,
    get_clickup_api_token,
    list_tasks_with_attachments,
    get_task_attachments,
    fetch_clickup_attachment,
    fetch_clickup_from_url,
    extract_task_id_from_url,
    is_wiki_url,
    fetch_clickup_wiki_from_url,
    list_workspaces,
    list_docs
)
from google_auth_oauthlib.flow import Flow
from google.oauth2.credentials import Credentials

# Load environment variables
load_dotenv()

# Initialize Flask app
app = Flask(__name__)
app.secret_key = os.getenv('FLASK_SECRET_KEY', 'dev-secret-key-change-in-production')

# Configure session settings for cross-origin requests
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = False  # Set to True in production with HTTPS
app.config['SESSION_COOKIE_HTTPONLY'] = True

# Global RAG client
rag_client = None


def login_required(f):
    """Decorator to require authentication for API endpoints."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return jsonify({
                'success': False,
                'error': 'Authentication required',
                'requires_auth': True
            }), 401
        return f(*args, **kwargs)
    return decorated_function


def check_rag_access(rag_uuid: str) -> Tuple[bool, Optional[Dict]]:
    """
    Check if the current user has access to a RAG.
    
    Args:
        rag_uuid: RAG UUID to check
        
    Returns:
        Tuple of (has_access, rag_data). If has_access is False, rag_data is None.
    """
    if 'user_id' not in session:
        return False, None
    
    user_id = session['user_id']
    rag_data = rag_client.db.get_rag_by_uuid(rag_uuid)
    
    if not rag_data:
        return False, None
    
    # Check if RAG belongs to the user
    if rag_data.get('user_id') != user_id:
        return False, None
    
    return True, rag_data


def get_rag_id_from_uuid(rag_uuid: str) -> Optional[int]:
    """
    Get RAG ID from UUID.
    
    Args:
        rag_uuid: RAG UUID
        
    Returns:
        RAG ID or None if not found
    """
    rag_data = rag_client.db.get_rag_by_uuid(rag_uuid)
    return rag_data['id'] if rag_data else None


def rag_access_required(f):
    """Decorator to require RAG access for endpoints that work with specific RAGs."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # Extract rag_uuid from kwargs (could be rag_uuid or notebook_uuid)
        rag_uuid = kwargs.get('rag_uuid') or kwargs.get('notebook_uuid')
        if not rag_uuid:
            return jsonify({
                'success': False,
                'error': 'RAG UUID not found'
            }), 400
        
        has_access, rag_data = check_rag_access(rag_uuid)
        if not has_access:
            return jsonify({
                'success': False,
                'error': 'RAG not found or access denied'
            }), 404
        
        # Add rag_id to kwargs for use in the function
        kwargs['rag_id'] = rag_data['id']
        
        return f(*args, **kwargs)
    return decorated_function


def api_key_required(f):
    """Decorator to require API key authentication."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        api_key = request.headers.get('X-API-Key') or request.headers.get('Authorization', '').replace('Bearer ', '')
        
        if not api_key:
            return jsonify({
                'success': False,
                'error': 'API key required. Provide it in X-API-Key header or Authorization: Bearer <key>'
            }), 401
        
        # Hash the provided key
        key_hash = hashlib.sha256(api_key.encode()).hexdigest()
        
        # Look up the key in database
        api_key_data = rag_client.db.get_api_key_by_hash(key_hash)
        
        if not api_key_data:
            return jsonify({
                'success': False,
                'error': 'Invalid API key'
            }), 401
        
        # Update last used timestamp
        rag_client.db.update_api_key_last_used(api_key_data['id'])
        
        # Add user_id to kwargs
        kwargs['user_id'] = api_key_data['user_id']
        
        return f(*args, **kwargs)
    return decorated_function


def initialize_rag_client():
    """Initialize RAG client with credentials from environment."""
    global rag_client
    
    api_key = os.getenv('GOOGLE_API_KEY')
    project_id = os.getenv('GOOGLE_CLOUD_PROJECT')
    location = os.getenv('LOCATION')
    model_name = os.getenv('MODEL_NAME', 'gemini-1.5-flash-002')
    enable_logging = os.getenv('RAG_ENABLE_LOGGING', 'true').lower() == 'true'
    logs_dir = os.getenv('RAG_LOGS_DIR', 'logs')
    
    if not all([api_key, project_id, location]):
        print("Error: Missing required environment variables.")
        print("Please ensure .env file contains:")
        print("  - GOOGLE_API_KEY")
        print("  - GOOGLE_CLOUD_PROJECT")
        print("  - LOCATION")
        return False
    
    try:
        rag_client = RAGClient(project_id, location, api_key, model_name, enable_logging=enable_logging, logs_dir=logs_dir)
        print(f"✓ Successfully initialized RAG client")
        print(f"  Project: {project_id}")
        print(f"  Location: {location}")
        print(f"  Model: {model_name}")
        print(f"  Logging: {'Enabled' if enable_logging else 'Disabled'}")
        if enable_logging:
            print(f"  Logs directory: {logs_dir}")
        return True
    except Exception as e:
        print(f"Error initializing RAG client: {str(e)}")
        return False


@app.route('/')
def index():
    """Render main chat interface."""
    return render_template('index.html')


# Authentication endpoints

@app.route('/api/auth/register', methods=['POST'])
def register():
    """Register a new user."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    data = request.get_json()
    
    if not data:
        return jsonify({
            'success': False,
            'error': 'Request body is required'
        }), 400
    
    email = data.get('email', '').strip()
    password = data.get('password', '')
    
    # Validation
    if not email or not password:
        return jsonify({
            'success': False,
            'error': 'Email and password are required'
        }), 400
    
    if len(password) < 6:
        return jsonify({
            'success': False,
            'error': 'Password must be at least 6 characters long'
        }), 400
    
    # Check if user already exists
    if rag_client.db.get_user_by_email(email):
        return jsonify({
            'success': False,
            'error': 'Email already exists'
        }), 400
    
    try:
        # Hash password
        password_hash = generate_password_hash(password)
        
        # Generate username from email (for backward compatibility with database schema)
        # Use email prefix before @ as username
        username = email.split('@')[0] if '@' in email else email
        
        # Ensure username is unique by appending number if needed
        base_username = username
        counter = 1
        while rag_client.db.get_user_by_username(username):
            username = f"{base_username}{counter}"
            counter += 1
        
        # Create user
        user_id = rag_client.db.create_user(username, email, password_hash)
        
        # Set session
        session['user_id'] = user_id
        session['username'] = username
        
        return jsonify({
            'success': True,
            'message': 'User registered successfully',
            'user': {
                'id': user_id,
                'username': username,
                'email': email
            }
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/auth/login', methods=['POST'])
def login():
    """Login user."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    data = request.get_json()
    
    if not data:
        return jsonify({
            'success': False,
            'error': 'Request body is required'
        }), 400
    
    email = data.get('email', '').strip()
    password = data.get('password', '')
    
    if not email or not password:
        return jsonify({
            'success': False,
            'error': 'Email and password are required'
        }), 400
    
    try:
        # Get user by email
        user = rag_client.db.get_user_by_email(email)
        
        if not user:
            return jsonify({
                'success': False,
                'error': 'Invalid email or password'
            }), 401
        
        # Check password
        if not check_password_hash(user['password_hash'], password):
            return jsonify({
                'success': False,
                'error': 'Invalid email or password'
            }), 401
        
        # Set session
        session['user_id'] = user['id']
        session['username'] = user.get('username', '')  # Keep for backward compatibility
        
        return jsonify({
            'success': True,
            'message': 'Login successful',
            'user': {
                'id': user['id'],
                'username': user.get('username', ''),
                'email': user['email']
            }
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/auth/logout', methods=['POST'])
def logout():
    """Logout user."""
    session.clear()
    return jsonify({
        'success': True,
        'message': 'Logged out successfully'
    })


@app.route('/api/auth/status', methods=['GET'])
def auth_status():
    """Check authentication status."""
    if 'user_id' in session:
        if not rag_client:
            return jsonify({
                'success': False,
                'error': 'RAG client not initialized'
            }), 500
        
        user = rag_client.db.get_user_by_id(session['user_id'])
        if user:
            return jsonify({
                'success': True,
                'authenticated': True,
                'user': {
                    'id': user['id'],
                    'username': user['username'],
                    'email': user['email']
                }
            })
    
    return jsonify({
        'success': True,
        'authenticated': False
    })


@app.route('/api/notebooks', methods=['GET'])
@login_required
def get_corpora():
    """Get list of available RAG corpora from database for the current user."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    try:
        user_id = session['user_id']
        # Get RAGs from database that have corpus_name (i.e., created in Vertex AI) for current user
        result = rag_client.list_managed_rags(user_id=user_id)
        
        if not result['success']:
            return jsonify({
                'success': False,
                'error': result.get('error', 'Failed to list RAGs')
            }), 500
        
        # Filter RAGs that have corpus_name and format for frontend
        corpora = []
        for rag_data in result['rags']:
            if rag_data.get('corpus_name'):
                corpora.append({
                    'uuid': rag_data['uuid'],  # Notebook UUID for navigation
                    'name': rag_data['corpus_name'],  # Full corpus name for queries
                    'display_name': rag_data['name'],  # Display name from database
                    'description': rag_data.get('description', 'No description')
                })
        
        return jsonify({
            'success': True,
            'corpora': corpora
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/query', methods=['POST'])
@login_required
def query_rag():
    """Query RAG corpus with user question and optional conversation history."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    data = request.get_json()
    
    if not data or 'corpus_name' not in data or 'query' not in data:
        return jsonify({
            'success': False,
            'error': 'Missing required parameters: corpus_name and query'
        }), 400
    
    corpus_name = data['corpus_name']
    query = data['query']
    history = data.get('history', [])  # Optional conversation history
    use_google_system_prompt = data.get('use_google_system_prompt', True)  # Use Google's auto-generated system prompt
    debug_system_prompt = data.get('debug_system_prompt', False)  # Debug system prompt analysis
    custom_system_prompt = data.get('custom_system_prompt')  # Optional custom/dynamic system prompt
    top_k = data.get('top_k', 10)  # Number of top documents to retrieve (default: 10)
    enable_reranking = data.get('enable_reranking', True)  # Enable LLM-based reranking (default: True)
    temperature = data.get('temperature')  # Optional temperature parameter
    
    try:
        result = rag_client.query_rag_with_generation(
            corpus_name, 
            query, 
            history,
            use_google_system_prompt=use_google_system_prompt,
            debug_system_prompt=debug_system_prompt,
            custom_system_prompt=custom_system_prompt,
            top_k=top_k,
            enable_reranking=enable_reranking,
            temperature=temperature
        )
        return jsonify(result)
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# RAG Management Endpoints

@app.route('/api/rags', methods=['GET'])
@login_required
def list_rags():
    """List all managed RAGs with statistics for the current user."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    try:
        user_id = session['user_id']
        result = rag_client.list_managed_rags(user_id=user_id)
        # Remove internal id from each RAG, keep only uuid for API responses
        if result.get('success') and result.get('rags'):
            for rag in result['rags']:
                if 'id' in rag:
                    del rag['id']
        return jsonify(result)
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/rags', methods=['POST'])
@login_required
def create_rag():
    """Create a new RAG corpus."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    data = request.get_json()
    
    if not data or 'name' not in data:
        return jsonify({
            'success': False,
            'error': 'Missing required parameter: name'
        }), 400
    
    name = data['name']
    description = data.get('description')
    display_name = data.get('display_name')
    user_id = session['user_id']
    
    # Validate that notebook name is unique for this user
    existing_rag = rag_client.db.get_rag_by_name(name, user_id)
    if existing_rag:
        return jsonify({
            'success': False,
            'error': f'Блокнот з назвою "{name}" вже існує. Будь ласка, оберіть іншу назву.',
            'validation_error': True
        }), 400
    
    try:
        result = rag_client.create_rag_corpus(name, user_id, description, display_name)
        return jsonify(result)
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/rags/<string:rag_uuid>', methods=['GET'])
@login_required
@rag_access_required
def get_rag(rag_uuid):
    """Get RAG information with statistics."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    try:
        rag_data = rag_client.db.get_rag_by_uuid(rag_uuid)
        if not rag_data:
            return jsonify({
                'success': False,
                'error': 'RAG not found'
            }), 404
        
        result = rag_client.get_rag_info(rag_data['id'])
        return jsonify(result)
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/rags/<string:rag_uuid>/buckets', methods=['GET'])
@login_required
@rag_access_required
def get_rag_buckets(rag_uuid, rag_id):
    """Get all buckets linked to a RAG."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    try:
        result = rag_client.get_rag_buckets(rag_id)
        return jsonify(result)
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/rags/<string:rag_uuid>/buckets', methods=['POST'])
@login_required
@rag_access_required
def add_bucket_to_rag(rag_uuid, rag_id):
    """Link a GCS bucket to a RAG."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    data = request.get_json()
    
    if not data or 'bucket_name' not in data or 'bucket_uri' not in data:
        return jsonify({
            'success': False,
            'error': 'Missing required parameters: bucket_name and bucket_uri'
        }), 400
    
    bucket_name = data['bucket_name']
    bucket_uri = data['bucket_uri']
    
    try:
        result = rag_client.add_bucket_to_rag(rag_id, bucket_name, bucket_uri)
        return jsonify(result)
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/rags/<string:rag_uuid>/import', methods=['POST'])
@login_required
@rag_access_required
def import_documents(rag_uuid, rag_id):
    """Import documents from a bucket to a RAG."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    data = request.get_json()
    
    if not data or 'bucket_id' not in data:
        return jsonify({
            'success': False,
            'error': 'Missing required parameter: bucket_id'
        }), 400
    
    bucket_id = data['bucket_id']
    file_paths = data.get('file_paths')  # Optional list of specific files
    
    try:
        result = rag_client.import_documents_from_bucket(rag_id, bucket_id, file_paths)
        return jsonify(result)
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/rags/<string:rag_uuid>/documents', methods=['GET'])
@login_required
@rag_access_required
def get_rag_documents(rag_uuid, rag_id):
    """Get all documents uploaded to a RAG."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    try:
        result = rag_client.get_rag_documents(rag_id)
        return jsonify(result)
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/rags/<string:rag_uuid>/imports', methods=['GET'])
@login_required
@rag_access_required
def get_rag_imports(rag_uuid, rag_id):
    """Get import history for a RAG."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    try:
        result = rag_client.get_rag_imports(rag_id)
        return jsonify(result)
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/rags/<string:rag_uuid>/upload', methods=['POST'])
@login_required
@rag_access_required
def upload_file(rag_uuid, rag_id):
    """Upload a file to RAG's bucket and automatically import it."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    # Check if file is present in request
    if 'file' not in request.files:
        return jsonify({
            'success': False,
            'error': 'No file provided'
        }), 400
    
    file = request.files['file']
    
    # Check if file has a filename
    if file.filename == '':
        return jsonify({
            'success': False,
            'error': 'No file selected'
        }), 400
    
    try:
        # Read file data
        file_data = file.read()
        filename = file.filename
        
        # Upload file to RAG
        result = rag_client.upload_file_to_rag(rag_id, file_data, filename)
        return jsonify(result)
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/rags/<string:rag_uuid>', methods=['DELETE'])
@login_required
@rag_access_required
def delete_rag(rag_uuid, rag_id):
    """Delete a RAG and all its related data."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    try:
        result = rag_client.delete_rag(rag_id)
        return jsonify(result)
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# Notebook Endpoints

@app.route('/api/notebooks', methods=['POST'])
@login_required
def create_notebook():
    """Create a new notebook (RAG) with files - async processing with immediate response."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    # Get form data
    name = request.form.get('name')
    description = request.form.get('description')
    
    if not name:
        return jsonify({
            'success': False,
            'error': 'Missing required parameter: name'
        }), 400
    
    # Validate that notebook name is unique
    existing_rag = rag_client.db.get_rag_by_name(name)
    if existing_rag:
        return jsonify({
            'success': False,
            'error': f'Блокнот з назвою "{name}" вже існує. Будь ласка, оберіть іншу назву.',
            'validation_error': True
        }), 400
    
    # Get uploaded files
    if 'files' not in request.files:
        return jsonify({
            'success': False,
            'error': 'No files provided'
        }), 400
    
    files = request.files.getlist('files')
    
    if not files or len(files) == 0:
        return jsonify({
            'success': False,
            'error': 'No files selected'
        }), 400
    
    try:
        import json
        import base64
        
        # Create RAG entry in database immediately (without corpus)
        rag_id = rag_client.db.create_rag(name=name, description=description)
        
        # Create task for RAG corpus creation
        task_data = json.dumps({
            'name': name,
            'description': description
        })
        rag_client.db.create_task(
            task_type='create_rag',
            rag_id=rag_id,
            priority=10,  # High priority for RAG creation
            task_data=task_data
        )
        
        # Create pending documents and tasks for each file
        document_ids = []
        for file in files:
            if file.filename:
                # Read file data
                file_data = file.read()
                file_size = len(file_data)
                
                # Create pending document
                document_id = rag_client.db.create_pending_document(
                    filename=file.filename,
                    rag_id=rag_id,
                    file_size=file_size
                )
                document_ids.append(document_id)
                
                # Encode file data as base64 for storage in task
                file_data_base64 = base64.b64encode(file_data).decode('utf-8')
                
                # Create task for file processing
                task_data = json.dumps({
                    'file_data': file_data_base64
                })
                rag_client.db.create_task(
                    task_type='process_file',
                    rag_id=rag_id,
                    document_id=document_id,
                    priority=5,  # Normal priority for file processing
                    task_data=task_data
                )
        
        # Return immediately with notebook info
        return jsonify({
            'success': True,
            'notebook_uuid': rag_uuid,
            'file_count': len(document_ids),
            'document_ids': document_ids,
            'status': 'processing',
            'message': 'Notebook created successfully. Files are being processed in the background.',
            'error': None
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/notebooks/create-with-documents', methods=['POST'])
@login_required
def create_notebook_with_documents():
    """Create a new notebook with multiple document sources (files, URLs, MCP) - async processing."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    # Get form data
    name = request.form.get('name')
    description = request.form.get('description')
    settings_json = request.form.get('settings')  # Optional settings JSON
    user_id = session['user_id']
    
    if not name:
        return jsonify({
            'success': False,
            'error': 'Missing required parameter: name'
        }), 400
    
    # Validate that notebook name is unique for this user
    existing_rag = rag_client.db.get_rag_by_name(name, user_id)
    if existing_rag:
        return jsonify({
            'success': False,
            'error': f'Блокнот з назвою "{name}" вже існує. Будь ласка, оберіть іншу назву.',
            'validation_error': True
        }), 400
    
    try:
        import json
        import base64
        
        # Create RAG entry in database immediately (without corpus)
        rag_id, rag_uuid = rag_client.db.create_rag(name=name, user_id=user_id, description=description)
        
        # Update settings if provided
        if settings_json:
            try:
                settings_data = json.loads(settings_json) if isinstance(settings_json, str) else settings_json
                settings_str = json.dumps(settings_data)
                rag_client.db.update_rag(rag_id, settings=settings_str)
            except Exception as settings_error:
                print(f"Warning: Failed to save settings: {settings_error}")
                # Don't fail creation if settings fail
        
        # Create task for RAG corpus creation
        task_data = json.dumps({
            'name': name,
            'description': description
        })
        rag_client.db.create_task(
            task_type='create_rag',
            rag_id=rag_id,
            priority=10,  # High priority for RAG creation
            task_data=task_data
        )
        
        document_ids = []
        
        # Process files
        files = request.files.getlist('files')
        for file in files:
            if file.filename:
                file_data = file.read()
                file_size = len(file_data)
                
                document_id = rag_client.db.create_pending_document(
                    filename=file.filename,
                    rag_id=rag_id,
                    file_size=file_size
                )
                document_ids.append(document_id)
                
                file_data_base64 = base64.b64encode(file_data).decode('utf-8')
                
                task_data = json.dumps({
                    'file_data': file_data_base64
                })
                rag_client.db.create_task(
                    task_type='process_file',
                    rag_id=rag_id,
                    document_id=document_id,
                    priority=5,
                    task_data=task_data
                )
        
        # Process URLs
        for key in request.form.keys():
            if key.startswith('url_'):
                url = request.form.get(key)
                if url:
                    # Fetch content from URL
                    fetch_result = fetch_url_content(url)
                    
                    if fetch_result['success']:
                        content = fetch_result['content']
                        title = fetch_result['title']
                        file_extension = fetch_result.get('file_extension', '.txt')
                        is_binary = fetch_result.get('is_binary', False)
                        
                        safe_title = title[:50] if title else "url_content"
                        safe_title = safe_title.replace('/', '_').replace('\\', '_').replace(':', '_')
                        filename = f"{safe_title}{file_extension}"
                        
                        if is_binary:
                            file_data = content
                        else:
                            file_data = content.encode('utf-8')
                        
                        document_id = rag_client.db.create_pending_document(
                            filename=filename,
                            rag_id=rag_id,
                            file_size=len(file_data),
                            source_url=url
                        )
                        document_ids.append(document_id)
                        
                        file_data_base64 = base64.b64encode(file_data).decode('utf-8')
                        
                        task_data = json.dumps({
                            'file_data': file_data_base64,
                            'source': 'url',
                            'source_url': url
                        })
                        rag_client.db.create_task(
                            task_type='process_file',
                            rag_id=rag_id,
                            document_id=document_id,
                            priority=5,
                            task_data=task_data
                        )
        
        # Process MCP - TEMPORARILY DISABLED
        # for key in request.form.keys():
        #     if key.startswith('mcp_'):
        #         mcp_config_str = request.form.get(key)
        #         if mcp_config_str:
        #             mcp_config = json.loads(mcp_config_str)
        #             server_command = mcp_config.get('server')
        #             resource_uri = mcp_config.get('resource')
        #             params_str = mcp_config.get('params', '{}')
        #             
        #             try:
        #                 params = json.loads(params_str) if params_str else {}
        #             except json.JSONDecodeError:
        #                 params = {}
        #             
        #             # Fetch content from MCP server
        #             fetch_result = fetch_mcp_resource_sync(server_command, resource_uri, params)
        #             
        #             if fetch_result['success']:
        #                 content = fetch_result['content']
        #                 name_from_mcp = fetch_result['name']
        #                 
        #                 filename = f"{name_from_mcp}.txt" if name_from_mcp else "mcp_content.txt"
        #                 filename = filename.replace('/', '_').replace('\\', '_')
        #                 
        #                 document_id = rag_client.db.create_pending_document(
        #                     filename=filename,
        #                     rag_id=rag_id,
        #                     file_size=len(content.encode('utf-8'))
        #                 )
        #                 document_ids.append(document_id)
        #                 
        #                 file_data_base64 = base64.b64encode(content.encode('utf-8')).decode('utf-8')
        #                 
        #                 task_data = json.dumps({
        #                     'file_data': file_data_base64,
        #                     'source': 'mcp',
        #                     'mcp_server': server_command,
        #                     'mcp_resource': resource_uri
        #                 })
        #                 rag_client.db.create_task(
        #                     task_type='process_file',
        #                     rag_id=rag_id,
        #                     document_id=document_id,
        #                     priority=5,
        #                     task_data=task_data
        #                 )
        
        # Process Google Docs URLs
        for key in request.form.keys():
            if key.startswith('google_doc_url_'):
                url = request.form.get(key)
                if url:
                    # Get token
                    user_id = session.get('user_id')
                    if not user_id:
                        continue  # Skip if not logged in
                    token_data = rag_client.db.get_google_oauth_token(user_id)
                    if not token_data:
                        continue  # Skip if not authenticated
                    
                    credentials = get_credentials_from_token_data(token_data)
                    if not credentials:
                        continue  # Skip if invalid credentials
                    
                    # Fetch content from Google Doc/Drive
                    fetch_result = fetch_google_doc_from_url(url, credentials)
                    
                    if fetch_result['success']:
                        content = fetch_result['content']
                        title = fetch_result['title']
                        mime_type = fetch_result.get('mime_type', '')
                        is_binary = fetch_result.get('is_binary', False)
                        original_filename = fetch_result.get('original_filename')
                        
                        # Generate filename using helper function to avoid duplicate extensions
                        filename = generate_filename_from_title(title, mime_type, original_filename)
                        
                        # Handle binary vs text content
                        if is_binary:
                            # For binary files, content must be bytes
                            if isinstance(content, bytes):
                                file_data = content
                            else:
                                # This shouldn't happen for binary files, but handle it
                                file_data = bytes(content) if content else b''
                        elif isinstance(content, bytes):
                            # Text content that came as bytes - decode first
                            file_data = content.decode('utf-8', errors='replace').encode('utf-8')
                        else:
                            # Text content as string - encode to bytes
                            file_data = content.encode('utf-8')
                        
                        document_id = rag_client.db.create_pending_document(
                            filename=filename,
                            rag_id=rag_id,
                            file_size=len(file_data),
                            source_url=url
                        )
                        document_ids.append(document_id)
                        
                        file_data_base64 = base64.b64encode(file_data).decode('utf-8')
                        
                        task_data = json.dumps({
                            'file_data': file_data_base64,
                            'source': 'google_doc',
                            'source_url': url,
                            'source_mime_type': mime_type,  # Store MIME type for proper content-type
                            'is_binary': is_binary
                        })
                        rag_client.db.create_task(
                            task_type='process_file',
                            rag_id=rag_id,
                            document_id=document_id,
                            priority=5,
                            task_data=task_data
                        )
        
        # Process ClickUp URLs - create background tasks instead of synchronous fetching
        for key in request.form.keys():
            if key.startswith('clickup_url_') and not key.endswith('_workspace_id') and not key.endswith('_page_ids'):
                url = request.form.get(key)
                if url:
                    # Get workspace_id if provided
                    workspace_id_key = f"{key}_workspace_id"
                    workspace_id = request.form.get(workspace_id_key)
                    
                    # Get page_ids if provided
                    page_ids_key = f"{key}_page_ids"
                    page_ids_str = request.form.get(page_ids_key)
                    page_ids = None
                    if page_ids_str:
                        try:
                            page_ids = json.loads(page_ids_str)
                        except:
                            page_ids = None
                    
                    # Get user_id for API token access in background task
                    user_id = session.get('user_id')
                    
                    # Create placeholder document so it shows up immediately
                    # For ClickUp URLs, we don't know how many documents will be fetched,
                    # so we create one placeholder that will be updated/replaced by the actual documents
                    placeholder_doc_id = rag_client.db.create_pending_document(
                        filename='ClickUp Document (завантаження...)',
                        rag_id=rag_id,
                        file_size=0,
                        source_url=url
                    )
                    document_ids.append(placeholder_doc_id)
                    
                    # Create background task for ClickUp URL fetching
                    # Pass placeholder_doc_id so handler can update or replace it
                    clickup_task_data = {
                        'user_id': user_id,
                        'clickup_type': 'url',
                        'url': url,
                        'workspace_id': workspace_id,
                        'page_ids': page_ids,
                        'placeholder_doc_id': placeholder_doc_id  # For updating/replacing placeholder
                    }
                    
                    rag_client.db.create_task(
                        task_type='process_clickup',
                        rag_id=rag_id,
                        document_id=placeholder_doc_id,  # Link task to placeholder document
                        priority=5,
                        task_data=json.dumps(clickup_task_data)
                    )
        
        # Process ClickUp attachments - create background tasks instead of synchronous fetching
        for key in request.form.keys():
            if key.startswith('clickup_') and not key.startswith('clickup_url_'):
                clickup_data_str = request.form.get(key)
                if clickup_data_str:
                    try:
                        clickup_data = json.loads(clickup_data_str)
                        task_id = clickup_data.get('task_id')
                        attachment_id = clickup_data.get('attachment_id')
                        
                        if task_id and attachment_id:
                            # Get user_id for API token access in background task
                            user_id = session.get('user_id')
                            
                            # Create placeholder document so it shows up immediately
                            # For attachments, we know there will be one document
                            source_url = f"https://app.clickup.com/t/{task_id}"
                            placeholder_doc_id = rag_client.db.create_pending_document(
                                filename='ClickUp File (завантаження...)',
                                rag_id=rag_id,
                                file_size=0,
                                source_url=source_url
                            )
                            document_ids.append(placeholder_doc_id)
                            
                            # Create background task for ClickUp attachment fetching
                            # Pass placeholder_doc_id so handler can update it
                            clickup_task_data = {
                                'user_id': user_id,
                                'clickup_type': 'attachment',
                                'task_id': task_id,
                                'attachment_id': attachment_id,
                                'placeholder_doc_id': placeholder_doc_id  # For updating placeholder
                            }
                            
                            rag_client.db.create_task(
                                task_type='process_clickup',
                                rag_id=rag_id,
                                document_id=placeholder_doc_id,  # Link task to placeholder document
                                priority=5,
                                task_data=json.dumps(clickup_task_data)
                            )
                    except (json.JSONDecodeError, KeyError) as e:
                        print(f"Error processing ClickUp attachment: {e}")
                        continue
        
        # Process Google Drive file IDs
        for key in request.form.keys():
            if key.startswith('google_drive_'):
                file_id = request.form.get(key)
                if file_id:
                    # Get token
                    user_id = session.get('user_id')
                    if not user_id:
                        continue  # Skip if not logged in
                    token_data = rag_client.db.get_google_oauth_token(user_id)
                    if not token_data:
                        continue  # Skip if not authenticated
                    
                    credentials = get_credentials_from_token_data(token_data)
                    if not credentials:
                        continue  # Skip if invalid credentials
                    
                    # Fetch content from Drive file
                    fetch_result = fetch_drive_file_content(file_id, credentials)
                    
                    if fetch_result['success']:
                        content = fetch_result['content']
                        title = fetch_result['title']
                        mime_type = fetch_result.get('mime_type', '')
                        is_binary = fetch_result.get('is_binary', False)
                        original_filename = fetch_result.get('original_filename')
                        
                        # Generate filename using helper function to avoid duplicate extensions
                        filename = generate_filename_from_title(title, mime_type, original_filename)
                        
                        # Handle binary vs text content
                        if is_binary:
                            # For binary files, content must be bytes
                            if isinstance(content, bytes):
                                file_data = content
                            else:
                                # This shouldn't happen for binary files, but handle it
                                file_data = bytes(content) if content else b''
                        elif isinstance(content, bytes):
                            # Text content that came as bytes - decode first
                            file_data = content.decode('utf-8', errors='replace').encode('utf-8')
                        else:
                            # Text content as string - encode to bytes
                            file_data = content.encode('utf-8')
                        
                        # Create source URL
                        source_url = f"https://drive.google.com/file/d/{file_id}/view"
                        
                        document_id = rag_client.db.create_pending_document(
                            filename=filename,
                            rag_id=rag_id,
                            file_size=len(file_data),
                            source_url=source_url
                        )
                        document_ids.append(document_id)
                        
                        file_data_base64 = base64.b64encode(file_data).decode('utf-8')
                        
                        task_data = json.dumps({
                            'file_data': file_data_base64,
                            'source': 'google_drive',
                            'source_url': source_url,
                            'file_id': file_id,
                            'source_mime_type': mime_type,  # Store MIME type for proper content-type
                            'is_binary': is_binary
                        })
                        rag_client.db.create_task(
                            task_type='process_file',
                            rag_id=rag_id,
                            document_id=document_id,
                            priority=5,
                            task_data=task_data
                        )
        
        # Return immediately with notebook info
        return jsonify({
            'success': True,
            'notebook_uuid': rag_uuid,
            'file_count': len(document_ids),
            'document_ids': document_ids,
            'status': 'processing',
            'message': 'Notebook created successfully. Documents are being processed in the background.',
            'error': None
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/notebooks/<string:notebook_uuid>', methods=['GET'])
@login_required
@rag_access_required
def get_notebook(notebook_uuid, rag_id):
    """Get notebook details with documents and statistics."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    try:
        # Get RAG info
        rag_result = rag_client.get_rag_info(rag_id)
        if not rag_result['success']:
            return jsonify(rag_result), 404
        
        # Get documents
        docs_result = rag_client.get_rag_documents(rag_id)
        
        # Combine results
        notebook = rag_result['rag']
        # Remove internal id, keep only uuid for API responses
        if 'id' in notebook:
            del notebook['id']
        notebook['statistics'] = rag_result['statistics']
        notebook['documents'] = docs_result.get('documents', [])
        
        # Calculate document statuses (new status values)
        completed_count = sum(1 for doc in notebook['documents'] if doc.get('status') == 'completed')
        pending_count = sum(1 for doc in notebook['documents'] if doc.get('status') == 'pending')
        uploading_count = sum(1 for doc in notebook['documents'] if doc.get('status') == 'uploading')
        processing_count = sum(1 for doc in notebook['documents'] if doc.get('status') == 'processing')
        failed_count = sum(1 for doc in notebook['documents'] if doc.get('status') == 'failed')
        
        # For backward compatibility, also check 'uploaded' status
        completed_count += sum(1 for doc in notebook['documents'] if doc.get('status') == 'uploaded')
        
        # Overall processing status
        processing_count_total = pending_count + uploading_count + processing_count
        
        notebook['completed_count'] = completed_count
        notebook['pending_count'] = pending_count
        notebook['uploading_count'] = uploading_count
        notebook['processing_count'] = processing_count_total
        notebook['failed_count'] = failed_count
        
        # Determine if RAG is ready for chat
        notebook['is_ready'] = (processing_count_total == 0 and completed_count > 0)
        
        return jsonify({
            'success': True,
            'notebook': notebook,
            'error': None
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/notebooks/<string:notebook_uuid>', methods=['PUT'])
@login_required
@rag_access_required
def update_notebook(notebook_uuid, rag_id):
    """Update notebook settings and metadata."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    try:
        data = request.get_json()
        if not data:
            return jsonify({
                'success': False,
                'error': 'No data provided'
            }), 400
        
        # Get current RAG data
        rag = rag_client.db.get_rag(rag_id)
        if not rag:
            return jsonify({
                'success': False,
                'error': 'Notebook not found'
            }), 404
        
        # Prepare update parameters
        update_params = {}
        
        if 'name' in data:
            new_name = data['name'].strip()
            if not new_name:
                return jsonify({
                    'success': False,
                    'error': 'Name cannot be empty'
                }), 400
            
            # Check if name is unique (excluding current notebook)
            existing = rag_client.db.get_rag_by_name(new_name, session['user_id'])
            if existing and existing['id'] != rag_id:
                return jsonify({
                    'success': False,
                    'error': f'Блокнот з назвою "{new_name}" вже існує. Будь ласка, оберіть іншу назву.',
                    'validation_error': True
                }), 400
            
            update_params['name'] = new_name
        
        if 'description' in data:
            update_params['description'] = data['description'] if data['description'] else None
        
        if 'settings' in data:
            import json as json_module
            settings_json = json_module.dumps(data['settings']) if data['settings'] else None
            update_params['settings'] = settings_json
        
        # Update RAG
        if update_params:
            success = rag_client.db.update_rag(rag_id, **update_params)
            if not success:
                return jsonify({
                    'success': False,
                    'error': 'Failed to update notebook'
                }), 500
        
        # Get updated RAG info
        rag_result = rag_client.get_rag_info(rag_id)
        if not rag_result['success']:
            return jsonify(rag_result), 500
        
        notebook = rag_result['rag']
        if 'id' in notebook:
            del notebook['id']
        
        return jsonify({
            'success': True,
            'notebook': notebook,
            'error': None
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/notebooks/<string:notebook_uuid>/status', methods=['GET'])
@login_required
@rag_access_required
def get_notebook_status(notebook_uuid, rag_id):
    """Get notebook status for polling (includes document list with statuses)."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    try:
        # Get documents
        docs_result = rag_client.get_rag_documents(rag_id)
        
        if not docs_result['success']:
            return jsonify(docs_result), 404
        
        documents = docs_result.get('documents', [])
        
        # Calculate status counts
        completed_count = sum(1 for doc in documents if doc.get('status') == 'completed')
        pending_count = sum(1 for doc in documents if doc.get('status') == 'pending')
        uploading_count = sum(1 for doc in documents if doc.get('status') == 'uploading')
        processing_count = sum(1 for doc in documents if doc.get('status') == 'processing')
        failed_count = sum(1 for doc in documents if doc.get('status') == 'failed')
        
        # For backward compatibility
        completed_count += sum(1 for doc in documents if doc.get('status') == 'uploaded')
        
        processing_count_total = pending_count + uploading_count + processing_count
        total_count = len(documents)
        
        # Determine if ready for chat
        is_ready = (processing_count_total == 0 and completed_count > 0)
        
        return jsonify({
            'success': True,
            'total_count': total_count,
            'completed_count': completed_count,
            'pending_count': pending_count,
            'uploading_count': uploading_count,
            'processing_count': processing_count_total,
            'failed_count': failed_count,
            'is_ready': is_ready,
            'documents': documents,  # Include documents list
            'error': None
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/notebooks/<string:notebook_uuid>/files', methods=['POST'])
@login_required
@rag_access_required
def add_files_to_notebook(notebook_uuid, rag_id):
    """Add more files to an existing notebook - async processing."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    # Get uploaded files
    if 'files' not in request.files:
        return jsonify({
            'success': False,
            'error': 'No files provided'
        }), 400
    
    files = request.files.getlist('files')
    
    if not files or len(files) == 0:
        return jsonify({
            'success': False,
            'error': 'No files selected'
        }), 400
    
    try:
        import json
        import base64
        
        # Verify notebook exists (already checked by decorator, but keep for clarity)
        # rag_id is already available from decorator
        
        # Create pending documents and tasks for each file
        document_ids = []
        for file in files:
            if file.filename:
                # Read file data
                file_data = file.read()
                file_size = len(file_data)
                
                # Create pending document
                document_id = rag_client.db.create_pending_document(
                    filename=file.filename,
                    rag_id=rag_id,
                    file_size=file_size
                )
                document_ids.append(document_id)
                
                # Encode file data as base64 for storage in task
                file_data_base64 = base64.b64encode(file_data).decode('utf-8')
                
                # Create task for file processing
                task_data = json.dumps({
                    'file_data': file_data_base64
                })
                rag_client.db.create_task(
                    task_type='process_file',
                    rag_id=rag_id,
                    document_id=document_id,
                    priority=5,  # Normal priority for file processing
                    task_data=task_data
                )
        
        return jsonify({
            'success': True,
            'uploaded_count': len(document_ids),
            'failed_count': 0,
            'document_ids': document_ids,
            'message': f'{len(document_ids)} файл(ів) додано. Обробка у фоні.',
            'error': None
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/notebooks/<string:notebook_uuid>/add-url', methods=['POST'])
@login_required
@rag_access_required
def add_url_to_notebook(notebook_uuid, rag_id):
    """Add document from URL to notebook - async processing."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    data = request.get_json()
    
    if not data or 'url' not in data:
        return jsonify({
            'success': False,
            'error': 'Missing required parameter: url'
        }), 400
    
    url = data['url']
    
    try:
        import json
        import base64
        
        # Verify notebook exists (already checked by decorator, but keep for clarity)
        # rag_id is already available from decorator
        
        # Fetch content from URL
        fetch_result = fetch_url_content(url)
        
        if not fetch_result['success']:
            return jsonify({
                'success': False,
                'error': fetch_result['error']
            }), 400
        
        content = fetch_result['content']
        title = fetch_result['title']
        file_extension = fetch_result.get('file_extension', '.txt')
        is_binary = fetch_result.get('is_binary', False)
        
        # Generate filename - keep original extension
        safe_title = title[:50] if title else "url_content"
        safe_title = safe_title.replace('/', '_').replace('\\', '_').replace(':', '_')
        filename = f"{safe_title}{file_extension}"
        
        # Handle binary vs text content
        if is_binary:
            file_data = content  # Already bytes
        else:
            file_data = content.encode('utf-8')
        
        # Create pending document with source URL
        document_id = rag_client.db.create_pending_document(
            filename=filename,
            rag_id=rag_id,
            file_size=len(file_data),
            source_url=url
        )
        
        # Encode content as base64 for storage in task
        file_data_base64 = base64.b64encode(file_data).decode('utf-8')
        
        # Create task for file processing
        task_data = json.dumps({
            'file_data': file_data_base64,
            'source': 'url',
            'source_url': url
        })
        rag_client.db.create_task(
            task_type='process_file',
            rag_id=rag_id,
            document_id=document_id,
            priority=5,
            task_data=task_data
        )
        
        return jsonify({
            'success': True,
            'document_id': document_id,
            'message': 'Document from URL added. Processing in background.',
            'error': None
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# MCP endpoint - TEMPORARILY DISABLED
# @app.route('/api/notebooks/<int:notebook_id>/add-mcp', methods=['POST'])
# def add_mcp_to_notebook(notebook_id):
#     """Add document from MCP server to notebook - async processing."""
#     if not rag_client:
#         return jsonify({
#             'success': False,
#             'error': 'RAG client not initialized'
#         }), 500
#     
#     data = request.get_json()
#     
#     if not data or 'server' not in data or 'resource' not in data:
#         return jsonify({
#             'success': False,
#             'error': 'Missing required parameters: server and resource'
#         }), 400
#     
#     server_command = data['server']
#     resource_uri = data['resource']
#     params_str = data.get('params', '{}')
#     
#     try:
#         import json
#         import base64
#         
#         # Verify notebook exists
#         rag_data = rag_client.db.get_rag(notebook_id)
#         if not rag_data:
#             return jsonify({
#                 'success': False,
#                 'error': 'Notebook not found'
#             }), 404
#         
#         # Parse params
#         try:
#             params = json.loads(params_str) if params_str else {}
#         except json.JSONDecodeError:
#             params = {}
#         
#         # Fetch content from MCP server
#         fetch_result = fetch_mcp_resource_sync(server_command, resource_uri, params)
#         
#         if not fetch_result['success']:
#             return jsonify({
#                 'success': False,
#                 'error': fetch_result['error']
#             }), 400
#         
#         content = fetch_result['content']
#         name = fetch_result['name']
#         
#         # Generate filename
#         filename = f"{name}.txt" if name else "mcp_content.txt"
#         filename = filename.replace('/', '_').replace('\\', '_')
#         
#         # Create pending document
#         document_id = rag_client.db.create_pending_document(
#             filename=filename,
#             rag_id=rag_id,
#             file_size=len(content.encode('utf-8'))
#         )
#         
#         # Encode content as base64 for storage in task
#         file_data_base64 = base64.b64encode(content.encode('utf-8')).decode('utf-8')
#         
#         # Create task for file processing
#         task_data = json.dumps({
#             'file_data': file_data_base64,
#             'source': 'mcp',
#             'mcp_server': server_command,
#             'mcp_resource': resource_uri
#         })
#         rag_client.db.create_task(
#             task_type='process_file',
#             rag_id=rag_id,
#             document_id=document_id,
#             priority=5,
#             task_data=task_data
#         )
#         
#         return jsonify({
#             'success': True,
#             'document_id': document_id,
#             'message': 'Document from MCP added. Processing in background.',
#             'error': None
#         })
#         
#     except Exception as e:
#         return jsonify({
#             'success': False,
#             'error': str(e)
#         }), 500


@app.route('/api/notebooks/<string:notebook_uuid>/documents/<int:document_id>', methods=['DELETE'])
@login_required
@rag_access_required
def delete_document(notebook_uuid, document_id, rag_id):
    """Delete a document from a notebook."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    try:
        result = rag_client.delete_document(rag_id, document_id)
        return jsonify(result)
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# Google OAuth 2.0 endpoints

@app.route('/api/auth/google/authorize', methods=['GET'])
@login_required
def google_oauth_authorize():
    """Start Google OAuth 2.0 flow."""
    client_id = os.getenv('GOOGLE_OAUTH_CLIENT_ID')
    client_secret = os.getenv('GOOGLE_OAUTH_CLIENT_SECRET')
    # Redirect to frontend instead of backend
    frontend_url = os.getenv('FRONTEND_URL', 'http://localhost:5173')
    redirect_uri = f'{frontend_url}/auth/google/callback'
    
    if not client_id or not client_secret:
        return jsonify({
            'success': False,
            'error': 'Google OAuth credentials not configured. Please set GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET in .env file.'
        }), 500
    
    try:
        flow = Flow.from_client_config(
            {
                'web': {
                    'client_id': client_id,
                    'client_secret': client_secret,
                    'auth_uri': 'https://accounts.google.com/o/oauth2/auth',
                    'token_uri': 'https://oauth2.googleapis.com/token',
                    'redirect_uris': [redirect_uri]
                }
            },
            scopes=SCOPES,
            redirect_uri=redirect_uri
        )
        
        authorization_url, state = flow.authorization_url(
            access_type='offline',
            include_granted_scopes='true',
            prompt='consent'
        )
        
        # Store state in session
        session['oauth_state'] = state
        
        return jsonify({
            'success': True,
            'authorization_url': authorization_url,
            'state': state  # Return state so frontend can verify it
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'Failed to start OAuth flow: {str(e)}'
        }), 500


@app.route('/api/auth/google/token', methods=['POST'])
@login_required
def google_oauth_token():
    """Handle Google OAuth 2.0 token exchange from frontend."""
    client_id = os.getenv('GOOGLE_OAUTH_CLIENT_ID')
    client_secret = os.getenv('GOOGLE_OAUTH_CLIENT_SECRET')
    frontend_url = os.getenv('FRONTEND_URL', 'http://localhost:5173')
    redirect_uri = f'{frontend_url}/auth/google/callback'
    
    if not client_id or not client_secret:
        return jsonify({
            'success': False,
            'error': 'Google OAuth credentials not configured'
        }), 500
    
    data = request.get_json()
    if not data:
        return jsonify({
            'success': False,
            'error': 'Request body is required'
        }), 400
    
    code = data.get('code')
    state = data.get('state')
    
    print(f"Token exchange request - code: {'present' if code else 'missing'}, state: {'present' if state else 'missing'}")
    
    if not code:
        return jsonify({
            'success': False,
            'error': 'Authorization code is required'
        }), 400
    
    # Verify state if provided (optional - session might not persist across redirects)
    # State verification is optional but recommended for security
    if state:
        # Try to verify from session if available
        if 'oauth_state' in session:
            if state != session.get('oauth_state'):
                return jsonify({
                    'success': False,
                    'error': 'Invalid state parameter'
                }), 400
        # If session doesn't have state, we'll still proceed (state might be verified on frontend)
    
    try:
        flow = Flow.from_client_config(
            {
                'web': {
                    'client_id': client_id,
                    'client_secret': client_secret,
                    'auth_uri': 'https://accounts.google.com/o/oauth2/auth',
                    'token_uri': 'https://oauth2.googleapis.com/token',
                    'redirect_uris': [redirect_uri]
                }
            },
            scopes=SCOPES,
            redirect_uri=redirect_uri
        )
        
        # Exchange code for token
        flow.fetch_token(code=code)
        credentials = flow.credentials
        
        # Save token to database
        token_data = {
            'access_token': credentials.token,
            'refresh_token': credentials.refresh_token,
            'token_uri': credentials.token_uri,
            'client_id': client_id,
            'client_secret': client_secret,
            'scopes': ','.join(credentials.scopes) if credentials.scopes else ','.join(SCOPES),
            'expires_at': credentials.expiry.isoformat() if credentials.expiry else None
        }
        
        user_id = session.get('user_id')
        if not user_id:
            return jsonify({
                'success': False,
                'error': 'User not authenticated'
            }), 401
        
        rag_client.db.save_google_oauth_token(user_id, token_data)
        
        # Clear state from session
        session.pop('oauth_state', None)
        
        return jsonify({
            'success': True,
            'message': 'Google account connected successfully'
        })
        
    except Exception as e:
        import traceback
        error_trace = traceback.format_exc()
        print(f"Error in token exchange: {str(e)}")
        print(f"Traceback: {error_trace}")
        return jsonify({
            'success': False,
            'error': f'Failed to complete OAuth flow: {str(e)}'
        }), 500


@app.route('/api/auth/google/callback', methods=['GET'])
def google_oauth_callback():
    """Legacy callback endpoint - kept for backward compatibility."""
    # This endpoint is no longer used, but kept for compatibility
    # Frontend now handles the callback and sends code to /api/auth/google/token
    return redirect('http://127.0.0.1:5173?google_auth=error&message=Please use the new authentication flow')


@app.route('/api/auth/google/status', methods=['GET'])
@login_required
def google_oauth_status():
    """Check Google OAuth authentication status."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    user_id = session.get('user_id')
    if not user_id:
        return jsonify({
            'success': False,
            'error': 'User not authenticated'
        }), 401
    
    token_data = rag_client.db.get_google_oauth_token(user_id)
    
    if token_data:
        # Check if token is still valid
        credentials = get_credentials_from_token_data(token_data)
        is_valid = credentials is not None
        
        return jsonify({
            'success': True,
            'authenticated': is_valid,
            'has_token': True
        })
    else:
        return jsonify({
            'success': True,
            'authenticated': False,
            'has_token': False
        })


@app.route('/api/auth/google/disconnect', methods=['POST'])
@login_required
def google_oauth_disconnect():
    """Disconnect Google OAuth (delete token)."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    user_id = session.get('user_id')
    if not user_id:
        return jsonify({
            'success': False,
            'error': 'User not authenticated'
        }), 401
    
    try:
        rag_client.db.delete_google_oauth_token(user_id)
        return jsonify({
            'success': True,
            'message': 'Disconnected successfully'
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# Google Docs/Drive endpoints

@app.route('/api/google-drive/files', methods=['GET'])
@login_required
def list_google_drive_files():
    """List files from Google Drive."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    # Get token
    user_id = session.get('user_id')
    if not user_id:
        return jsonify({
            'success': False,
            'error': 'User not authenticated'
        }), 401
    
    token_data = rag_client.db.get_google_oauth_token(user_id)
    if not token_data:
        return jsonify({
            'success': False,
            'error': 'Not authenticated. Please connect your Google account first.',
            'requires_auth': True
        }), 401
    
    credentials = get_credentials_from_token_data(token_data)
    if not credentials:
        return jsonify({
            'success': False,
            'error': 'Invalid credentials. Please reconnect your Google account.',
            'requires_auth': True
        }), 401
    
    try:
        query = request.args.get('query', None)
        max_results = int(request.args.get('max_results', 100))
        
        result = list_drive_files(credentials, query, max_results)
        return jsonify(result)
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/notebooks/<string:notebook_uuid>/add-google-doc', methods=['POST'])
@login_required
@rag_access_required
def add_google_doc_to_notebook(notebook_uuid, rag_id):
    """Add Google Doc/Drive file from URL to notebook - async processing."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    data = request.get_json()
    
    if not data or 'url' not in data:
        return jsonify({
            'success': False,
            'error': 'Missing required parameter: url'
        }), 400
    
    url = data['url']
    
    try:
        import base64
        
        # Verify notebook exists (already checked by decorator, but keep for clarity)
        # rag_id is already available from decorator
        
        # Get token
        user_id = session.get('user_id')
        if not user_id:
            return jsonify({
                'success': False,
                'error': 'User not authenticated'
            }), 401
        
        token_data = rag_client.db.get_google_oauth_token(user_id)
        if not token_data:
            return jsonify({
                'success': False,
                'error': 'Not authenticated. Please connect your Google account first.',
                'requires_auth': True
            }), 401
        
        credentials = get_credentials_from_token_data(token_data)
        if not credentials:
            return jsonify({
                'success': False,
                'error': 'Invalid credentials. Please reconnect your Google account.',
                'requires_auth': True
            }), 401
        
        # Fetch content from Google Doc/Drive
        fetch_result = fetch_google_doc_from_url(url, credentials)
        
        if not fetch_result['success']:
            return jsonify({
                'success': False,
                'error': fetch_result['error']
            }), 400
        
        content = fetch_result['content']
        title = fetch_result['title']
        mime_type = fetch_result.get('mime_type', '')
        is_binary = fetch_result.get('is_binary', False)
        original_filename = fetch_result.get('original_filename')
        
        # Generate filename using helper function to avoid duplicate extensions
        filename = generate_filename_from_title(title, mime_type, original_filename)
        
        # Handle binary vs text content
        if is_binary:
            # For binary files, content must be bytes
            if isinstance(content, bytes):
                file_data = content
            else:
                # This shouldn't happen for binary files, but handle it
                file_data = bytes(content) if content else b''
        elif isinstance(content, bytes):
            # Text content that came as bytes - decode first
            file_data = content.decode('utf-8', errors='replace').encode('utf-8')
        else:
            # Text content as string - encode to bytes
            file_data = content.encode('utf-8')
        
        # Create pending document with source URL
        document_id = rag_client.db.create_pending_document(
            filename=filename,
            rag_id=rag_id,
            file_size=len(file_data),
            source_url=url
        )
        
        # Encode content as base64 for storage in task
        # file_data should always be bytes at this point
        file_data_base64 = base64.b64encode(file_data).decode('utf-8')
        
        # Create task for file processing
        task_data = json.dumps({
            'file_data': file_data_base64,
            'source': 'google_doc',
            'source_url': url,
            'source_mime_type': mime_type,  # Store MIME type for proper content-type
            'is_binary': is_binary
        })
        rag_client.db.create_task(
            task_type='process_file',
            rag_id=rag_id,
            document_id=document_id,
            priority=5,
            task_data=task_data
        )
        
        return jsonify({
            'success': True,
            'document_id': document_id,
            'message': 'Google document added. Processing in background.',
            'error': None
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/notebooks/<string:notebook_uuid>/add-google-drive', methods=['POST'])
@login_required
@rag_access_required
def add_google_drive_file_to_notebook(notebook_uuid, rag_id):
    """Add Google Drive file by ID to notebook - async processing."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    data = request.get_json()
    
    if not data or 'file_id' not in data:
        return jsonify({
            'success': False,
            'error': 'Missing required parameter: file_id'
        }), 400
    
    file_id = data['file_id']
    
    try:
        import base64
        
        # Verify notebook exists (already checked by decorator, but keep for clarity)
        # rag_id is already available from decorator
        
        # Get token
        user_id = session.get('user_id')
        if not user_id:
            return jsonify({
                'success': False,
                'error': 'User not authenticated'
            }), 401
        
        token_data = rag_client.db.get_google_oauth_token(user_id)
        if not token_data:
            return jsonify({
                'success': False,
                'error': 'Not authenticated. Please connect your Google account first.',
                'requires_auth': True
            }), 401
        
        credentials = get_credentials_from_token_data(token_data)
        if not credentials:
            return jsonify({
                'success': False,
                'error': 'Invalid credentials. Please reconnect your Google account.',
                'requires_auth': True
            }), 401
        
        # Fetch content from Drive file
        fetch_result = fetch_drive_file_content(file_id, credentials)
        
        if not fetch_result['success']:
            return jsonify({
                'success': False,
                'error': fetch_result['error']
            }), 400
        
        content = fetch_result['content']
        title = fetch_result['title']
        mime_type = fetch_result.get('mime_type', '')
        is_binary = fetch_result.get('is_binary', False)
        original_filename = fetch_result.get('original_filename')
        
        # Generate filename using helper function to avoid duplicate extensions
        filename = generate_filename_from_title(title, mime_type, original_filename)
        
        # Handle binary vs text content
        if is_binary:
            # For binary files, content must be bytes
            if isinstance(content, bytes):
                file_data = content
            else:
                # This shouldn't happen for binary files, but handle it
                file_data = bytes(content) if content else b''
        elif isinstance(content, bytes):
            # Text content that came as bytes - decode first
            file_data = content.decode('utf-8', errors='replace').encode('utf-8')
        else:
            # Text content as string - encode to bytes
            file_data = content.encode('utf-8')
        
        # Create source URL
        source_url = f"https://drive.google.com/file/d/{file_id}/view"
        
        # Create pending document
        document_id = rag_client.db.create_pending_document(
            filename=filename,
            rag_id=rag_id,
            file_size=len(file_data),
            source_url=source_url
        )
        
        # Encode content as base64 for storage in task
        # file_data should always be bytes at this point
        file_data_base64 = base64.b64encode(file_data).decode('utf-8')
        
        # Create task for file processing
        task_data = json.dumps({
            'file_data': file_data_base64,
            'source': 'google_drive',
            'source_url': source_url,
            'file_id': file_id,
            'source_mime_type': mime_type,  # Store MIME type for proper content-type
            'is_binary': is_binary
        })
        rag_client.db.create_task(
            task_type='process_file',
            rag_id=rag_id,
            document_id=document_id,
            priority=5,
            task_data=task_data
        )
        
        return jsonify({
            'success': True,
            'document_id': document_id,
            'message': 'Drive file added. Processing in background.',
            'error': None
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# ClickUp endpoints

@app.route('/api/clickup/api-token', methods=['GET', 'POST', 'PUT', 'DELETE'])
@login_required
def manage_clickup_api_token():
    """Get, save, update, or delete ClickUp API token for current user."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    user_id = session['user_id']
    
    if request.method == 'GET':
        # Get current token (masked)
        token = rag_client.db.get_clickup_api_token(user_id)
        if token:
            # Return masked token (show only last 4 characters)
            masked_token = '*' * (len(token) - 4) + token[-4:] if len(token) > 4 else '****'
            return jsonify({
                'success': True,
                'has_token': True,
                'token_preview': masked_token
            })
        else:
            return jsonify({
                'success': True,
                'has_token': False
            })
    
    elif request.method == 'POST' or request.method == 'PUT':
        # Save or update token
        data = request.get_json()
        if not data or 'api_token' not in data:
            return jsonify({
                'success': False,
                'error': 'api_token is required'
            }), 400
        
        api_token = data['api_token'].strip()
        if not api_token:
            return jsonify({
                'success': False,
                'error': 'api_token cannot be empty'
            }), 400
        
        try:
            rag_client.db.save_clickup_api_token(user_id, api_token)
            return jsonify({
                'success': True,
                'message': 'ClickUp API token saved successfully'
            })
        except Exception as e:
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500
    
    elif request.method == 'DELETE':
        # Delete token
        try:
            deleted = rag_client.db.delete_clickup_api_token(user_id)
            if deleted:
                return jsonify({
                    'success': True,
                    'message': 'ClickUp API token deleted successfully'
                })
            else:
                return jsonify({
                    'success': False,
                    'error': 'Token not found'
                }), 404
        except Exception as e:
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500


@app.route('/api/clickup/tasks', methods=['GET'])
@login_required
def list_clickup_tasks():
    """List tasks with attachments from ClickUp."""
    user_id = session['user_id']
    api_token = get_clickup_api_token(user_id, rag_client.db if rag_client else None)
    if not api_token:
        return jsonify({
            'success': False,
            'error': 'ClickUp API token not configured. Please configure your API token in settings.',
            'requires_auth': True
        }), 401
    
    try:
        list_id = request.args.get('list_id')
        space_id = request.args.get('space_id')
        folder_id = request.args.get('folder_id')
        query = request.args.get('query')
        
        result = list_tasks_with_attachments(
            api_token=api_token,
            list_id=list_id,
            space_id=space_id,
            folder_id=folder_id,
            query=query
        )
        return jsonify(result)
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/clickup/tasks/<task_id>/attachments', methods=['GET'])
@login_required
def get_clickup_task_attachments(task_id):
    """Get attachments for a specific ClickUp task."""
    user_id = session['user_id']
    api_token = get_clickup_api_token(user_id, rag_client.db if rag_client else None)
    if not api_token:
        return jsonify({
            'success': False,
            'error': 'ClickUp API token not configured. Please configure your API token in settings.',
            'requires_auth': True
        }), 401
    
    try:
        result = get_task_attachments(api_token, task_id)
        return jsonify(result)
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/clickup/workspaces', methods=['GET'])
@login_required
def list_clickup_workspaces():
    """List all available ClickUp workspaces."""
    user_id = session['user_id']
    api_token = get_clickup_api_token(user_id, rag_client.db if rag_client else None)
    if not api_token:
        return jsonify({
            'success': False,
            'error': 'ClickUp API token not configured. Please configure your API token in settings.',
            'requires_auth': True
        }), 401
    
    try:
        result = list_workspaces(api_token)
        return jsonify(result)
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/clickup/workspaces/<workspace_id>/docs', methods=['GET'])
@login_required
def list_clickup_docs(workspace_id):
    """List all docs in a ClickUp workspace with pagination and search."""
    user_id = session['user_id']
    api_token = get_clickup_api_token(user_id, rag_client.db if rag_client else None)
    if not api_token:
        return jsonify({
            'success': False,
            'error': 'ClickUp API token not configured. Please configure your API token in settings.',
            'requires_auth': True
        }), 401
    
    try:
        # Load all docs - search is handled client-side
        result = list_docs(api_token, workspace_id, load_all=True)
        return jsonify(result)
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/clickup/workspaces/<workspace_id>/docs/<doc_id>/pages', methods=['GET'])
@login_required
def list_clickup_doc_pages(workspace_id, doc_id):
    """List all pages in a ClickUp document."""
    user_id = session['user_id']
    api_token = get_clickup_api_token(user_id, rag_client.db if rag_client else None)
    if not api_token:
        return jsonify({
            'success': False,
            'error': 'ClickUp API token not configured. Please configure your API token in settings.',
            'requires_auth': True
        }), 401
    
    try:
        result = list_doc_pages(api_token, workspace_id, doc_id)
        return jsonify(result)
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/notebooks/<string:notebook_uuid>/add-clickup', methods=['POST'])
@login_required
@rag_access_required
def add_clickup_file_to_notebook(notebook_uuid, rag_id):
    """Add ClickUp attachment to notebook - async processing."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    data = request.get_json()
    
    if not data or 'task_id' not in data or 'attachment_id' not in data:
        return jsonify({
            'success': False,
            'error': 'Missing required parameters: task_id and attachment_id'
        }), 400
    
    task_id = data['task_id']
    attachment_id = data['attachment_id']
    
    try:
        import base64
        
        # Verify notebook exists (already checked by decorator, but keep for clarity)
        # rag_id is already available from decorator
        
        # Get API token
        user_id = session['user_id']
        api_token = get_clickup_api_token(user_id, rag_client.db if rag_client else None)
        if not api_token:
            return jsonify({
                'success': False,
                'error': 'ClickUp API token not configured. Please configure your API token in settings.',
                'requires_auth': True
            }), 401
        
        # Fetch attachment from ClickUp
        fetch_result = fetch_clickup_attachment(api_token, task_id, attachment_id)
        
        if not fetch_result['success']:
            return jsonify({
                'success': False,
                'error': fetch_result['error']
            }), 400
        
        content = fetch_result['content']
        filename = fetch_result['filename']
        mime_type = fetch_result.get('mime_type', '')
        is_binary = fetch_result.get('is_binary', False)
        
        # Handle binary vs text content
        if is_binary:
            # For binary files, content must be bytes
            if isinstance(content, bytes):
                file_data = content
            else:
                file_data = bytes(content) if content else b''
        elif isinstance(content, bytes):
            # Text content that came as bytes - decode first
            file_data = content.decode('utf-8', errors='replace').encode('utf-8')
        else:
            # Text content as string - encode to bytes
            file_data = content.encode('utf-8')
        
        # Create source URL
        source_url = f"https://app.clickup.com/t/{task_id}"
        
        # Create pending document
        document_id = rag_client.db.create_pending_document(
            filename=filename,
            rag_id=rag_id,
            file_size=len(file_data),
            source_url=source_url
        )
        
        # Encode content as base64 for storage in task
        file_data_base64 = base64.b64encode(file_data).decode('utf-8')
        
        # Create task for file processing
        task_data = json.dumps({
            'file_data': file_data_base64,
            'source': 'clickup',
            'source_url': source_url,
            'task_id': task_id,
            'attachment_id': attachment_id,
            'source_mime_type': mime_type,
            'is_binary': is_binary
        })
        rag_client.db.create_task(
            task_type='process_file',
            rag_id=rag_id,
            document_id=document_id,
            priority=5,
            task_data=task_data
        )
        
        return jsonify({
            'success': True,
            'document_id': document_id,
            'message': 'ClickUp file added. Processing in background.',
            'error': None
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# API Key Management Endpoints

@app.route('/api/api-keys', methods=['GET'])
@login_required
def list_api_keys():
    """List all API keys for the current user."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    try:
        user_id = session['user_id']
        api_keys = rag_client.db.list_api_keys(user_id)
        
        # Remove sensitive data, keep only preview
        safe_keys = []
        for key in api_keys:
            safe_keys.append({
                'id': key['id'],
                'key_preview': key['key_preview'],
                'name': key.get('name'),
                'created_at': key['created_at'],
                'last_used_at': key.get('last_used_at'),
                'is_active': bool(key.get('is_active', 1))
            })
        
        return jsonify({
            'success': True,
            'api_keys': safe_keys
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/api-keys', methods=['POST'])
@login_required
def create_api_key():
    """Generate a new API key for the current user."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    data = request.get_json() or {}
    name = data.get('name', '').strip()
    
    try:
        user_id = session['user_id']
        
        # Generate a secure API key
        api_key = f"rag_{secrets.token_urlsafe(32)}"
        key_hash = hashlib.sha256(api_key.encode()).hexdigest()
        key_preview = f"{api_key[:8]}...{api_key[-4:]}"
        
        # Save to database
        key_id = rag_client.db.create_api_key(
            user_id=user_id,
            key_hash=key_hash,
            key_preview=key_preview,
            name=name if name else None
        )
        
        # Return the full key only once (for user to copy)
        return jsonify({
            'success': True,
            'api_key': api_key,  # Only returned on creation
            'key_preview': key_preview,
            'key_id': key_id,
            'name': name,
            'message': 'API key created successfully. Save it now - it will not be shown again.'
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/api-keys/<int:key_id>', methods=['DELETE'])
@login_required
def delete_api_key(key_id):
    """Delete (deactivate) an API key."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    try:
        user_id = session['user_id']
        success = rag_client.db.delete_api_key(key_id, user_id)
        
        if success:
            return jsonify({
                'success': True,
                'message': 'API key deleted successfully'
            })
        else:
            return jsonify({
                'success': False,
                'error': 'API key not found or access denied'
            }), 404
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# Public API Endpoint for RAG Chat

@app.route('/api/notebooks/<string:notebook_uuid>/chat', methods=['POST'])
@api_key_required
def api_chat(notebook_uuid, user_id):
    """Public API endpoint for chatting with RAG notebooks using API key."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    data = request.get_json() or {}
    
    if 'query' not in data:
        return jsonify({
            'success': False,
            'error': 'Missing required parameter: query'
        }), 400
    
    query = data['query']
    history = data.get('history', [])
    
    # Check if user has access to this notebook
    rag_data = rag_client.db.get_rag_by_uuid(notebook_uuid)
    if not rag_data:
        return jsonify({
            'success': False,
            'error': 'Notebook not found'
        }), 404
    
    if rag_data.get('user_id') != user_id:
        return jsonify({
            'success': False,
            'error': 'Access denied to this notebook'
        }), 403
    
    if not rag_data.get('corpus_name'):
        return jsonify({
            'success': False,
            'error': 'Notebook is not ready for chat yet'
        }), 400
    
    corpus_name = rag_data['corpus_name']
    
    # Get notebook settings if available
    settings = {}
    if rag_data.get('settings'):
        try:
            settings = json.loads(rag_data['settings']) if isinstance(rag_data['settings'], str) else rag_data['settings']
        except:
            pass
    
    # Extract query parameters
    use_google_system_prompt = data.get('use_google_system_prompt', True)
    custom_system_prompt = data.get('custom_system_prompt')
    top_k = data.get('top_k', settings.get('top_k', 10))
    enable_reranking = data.get('enable_reranking', settings.get('enable_reranking', True))
    temperature = data.get('temperature', settings.get('temperature'))
    
    # Use custom system prompt if set in notebook settings
    if settings.get('use_custom_prompt') and settings.get('custom_system_prompt'):
        custom_system_prompt = settings['custom_system_prompt']
        use_google_system_prompt = False
    
    try:
        result = rag_client.query_rag_with_generation(
            corpus_name,
            query,
            history,
            use_google_system_prompt=use_google_system_prompt,
            custom_system_prompt=custom_system_prompt,
            top_k=top_k,
            enable_reranking=enable_reranking,
            temperature=temperature
        )
        return jsonify(result)
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/notebooks/<string:notebook_uuid>/add-clickup-url', methods=['POST'])
@login_required
@rag_access_required
def add_clickup_url_to_notebook(notebook_uuid, rag_id):
    """Add ClickUp attachment(s) from URL to notebook - async processing."""
    if not rag_client:
        return jsonify({
            'success': False,
            'error': 'RAG client not initialized'
        }), 500
    
    data = request.get_json()
    
    if not data or 'url' not in data:
        return jsonify({
            'success': False,
            'error': 'Missing required parameter: url'
        }), 400
    
    url = data['url']
    attachment_id = data.get('attachment_id')  # Optional: specific attachment to fetch
    workspace_id = data.get('workspace_id')  # Optional: workspace/space ID (needed for doc URLs)
    page_ids = data.get('page_ids')  # Optional: list of page IDs to fetch for doc URLs
    
    try:
        import base64
        
        # Verify notebook exists (already checked by decorator, but keep for clarity)
        # rag_id is already available from decorator
        
        # Get API token
        user_id = session['user_id']
        api_token = get_clickup_api_token(user_id, rag_client.db if rag_client else None)
        if not api_token:
            return jsonify({
                'success': False,
                'error': 'ClickUp API token not configured. Please configure your API token in settings.',
                'requires_auth': True
            }), 401
        
        # Fetch attachments from ClickUp URL
        fetch_result = fetch_clickup_from_url(api_token, url, attachment_id, workspace_id, page_ids)
        
        if not fetch_result['success']:
            return jsonify({
                'success': False,
                'error': fetch_result['error']
            }), 400
        
        attachments = fetch_result.get('attachments', [])
        print(f"DEBUG: add_clickup_url_to_notebook - received {len(attachments)} attachments")
        for i, att in enumerate(attachments):
            print(f"DEBUG: Attachment {i+1}: filename={att.get('filename')}, page_name={att.get('attachment_name')}")
        
        if not attachments:
            # Check if it was a wiki URL
            if is_wiki_url(url):
                return jsonify({
                    'success': False,
                    'error': 'Failed to fetch wiki/doc content. Please check the URL and your API token permissions.'
                }), 400
            else:
                return jsonify({
                    'success': False,
                    'error': 'No attachments found in the task'
                }), 400
        
        document_ids = []
        
        # Process each attachment
        for attachment in attachments:
            content = attachment['content']
            filename = attachment['filename']
            mime_type = attachment.get('mime_type', '')
            is_binary = attachment.get('is_binary', False)
            task_id = attachment.get('task_id')  # May be None for wiki
            att_id = attachment['attachment_id']
            
            # Handle binary vs text content
            if is_binary:
                if isinstance(content, bytes):
                    file_data = content
                else:
                    file_data = bytes(content) if content else b''
            elif isinstance(content, bytes):
                file_data = content.decode('utf-8', errors='replace').encode('utf-8')
            else:
                file_data = content.encode('utf-8')
            
            # Create source URL
            if attachment.get('is_wiki'):
                # For wiki, use original URL
                source_url = url
            else:
                source_url = f"https://app.clickup.com/t/{task_id}"
            
            # Create pending document
            document_id = rag_client.db.create_pending_document(
                filename=filename,
                rag_id=rag_id,
                file_size=len(file_data),
                source_url=source_url
            )
            document_ids.append(document_id)
            
            # Encode content as base64 for storage in task
            file_data_base64 = base64.b64encode(file_data).decode('utf-8')
            
            # Create task for file processing
            task_data_dict = {
                'file_data': file_data_base64,
                'source': 'clickup',
                'source_url': source_url,
                'source_mime_type': mime_type,
                'is_binary': is_binary
            }
            
            # Add task_id and attachment_id only if not wiki
            if not attachment.get('is_wiki'):
                task_data_dict['task_id'] = task_id
                task_data_dict['attachment_id'] = att_id
            else:
                # For wiki, use wiki_id as attachment_id
                task_data_dict['attachment_id'] = att_id
                task_data_dict['is_wiki'] = True
            
            task_data = json.dumps(task_data_dict)
            rag_client.db.create_task(
                task_type='process_file',
                rag_id=rag_id,
                document_id=document_id,
                priority=5,
                task_data=task_data
            )
        
        return jsonify({
            'success': True,
            'document_ids': document_ids,
            'count': len(document_ids),
            'message': f'{len(document_ids)} file(s) from ClickUp added. Processing in background.',
            'error': None
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


if __name__ == '__main__':
    print("="*60)
    print("VERTEX AI RAG CHAT WEB APPLICATION")
    print("="*60)
    print()
    
    if not initialize_rag_client():
        print("\nFailed to initialize. Please check your configuration.")
        sys.exit(1)
    
    print()
    print("Starting web server...")
    print("Access the application at: http://127.0.0.1:5000")
    print("Press Ctrl+C to stop the server")
    print("="*60)
    print()
    
    app.run(debug=True, host='127.0.0.1', port=5000)
