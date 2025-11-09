#!/usr/bin/env python3
"""
Task handlers - independent business logic for processing tasks.
These handlers are decoupled from the worker and can be used by any worker implementation.
"""

import os
import json
import base64
import re
from datetime import datetime
from typing import Dict, Optional
from database import RAGDatabase
from google.cloud import storage
from vertexai.preview import rag as vertex_rag
from clickup_fetcher import (
    get_clickup_api_token,
    fetch_clickup_attachment,
    fetch_clickup_from_url,
)


def handle_create_rag(task: dict, db: RAGDatabase, project_id: str, location: str) -> Dict:
    """
    Handle RAG corpus creation task.
    
    Args:
        task: Task dictionary with rag_id and task_data (JSON with name, description)
        db: Database instance
        project_id: Google Cloud project ID
        location: Google Cloud location
        
    Returns:
        Dictionary with 'success' and 'error' keys
    """
    task_id = task['id']
    rag_id = task['rag_id']
    
    # Parse task data
    task_data = json.loads(task['task_data']) if task['task_data'] else {}
    name = task_data.get('name', f'RAG-{rag_id}')
    description = task_data.get('description')
    
    print(f"  Creating RAG corpus: {name}")
    
    # Get RAG from database (it should already exist)
    rag_data = db.get_rag(rag_id)
    if not rag_data:
        raise ValueError(f"RAG {rag_id} not found in database")
    
    # Check if corpus already exists (in case of retry)
    if rag_data.get('corpus_name'):
        print(f"  ℹ RAG corpus already exists: {rag_data['corpus_name']}")
        # Just verify bucket exists
        buckets = db.list_buckets_for_rag(rag_id)
        if buckets:
            print(f"  ✓ Bucket already linked: {buckets[0]['name']}")
            return {'success': True, 'error': None}
        # If no bucket, we need to create one
    
    # Create Vertex AI corpus only (RAG entry already exists in DB)
    try:
        # Create RAG corpus in Vertex AI
        corpus = vertex_rag.create_corpus(display_name=name, description=description)
        corpus_name = corpus.name
        
        # Update existing RAG entry with corpus_name
        db.update_rag_corpus_name(rag_id, corpus_name)
        print(f"  ✓ RAG corpus created: {corpus_name}")
        
        # Generate unique bucket name
        sanitized_name = re.sub(r'[^a-z0-9-]', '-', name.lower())
        sanitized_name = re.sub(r'-+', '-', sanitized_name).strip('-')
        timestamp = datetime.now().strftime('%Y%m%d-%H%M%S')
        bucket_name = f"rag-{sanitized_name}-{timestamp}"[:63]
        
        # Create GCS bucket
        storage_client = storage.Client(project=project_id)
        bucket = storage_client.bucket(bucket_name)
        bucket_location = location.upper()
        
        print(f"  Creating bucket '{bucket_name}' in location '{bucket_location}'...")
        bucket = storage_client.create_bucket(bucket, location=bucket_location)
        
        # Link bucket to RAG in database
        bucket_uri = f"gs://{bucket_name}"
        bucket_id = db.add_bucket(name=bucket_name, bucket_uri=bucket_uri, rag_id=rag_id)
        
        print(f"  ✓ Bucket created and linked: {bucket_name}")
        
        return {'success': True, 'error': None}
        
    except Exception as e:
        # If corpus was created but bucket failed, we should still update the corpus_name
        if 'corpus_name' in locals():
            db.update_rag_corpus_name(rag_id, corpus_name)
        raise Exception(f"Failed to create RAG infrastructure: {str(e)}")


def handle_process_file(task: dict, db: RAGDatabase, project_id: str) -> Dict:
    """
    Handle file upload and import task.
    
    Args:
        task: Task dictionary with document_id and task_data (JSON with file_data)
        db: Database instance
        project_id: Google Cloud project ID
        
    Returns:
        Dictionary with 'success' and 'error' keys
    """
    task_id = task['id']
    rag_id = task['rag_id']
    document_id = task['document_id']
    
    if not document_id:
        raise ValueError("document_id is required for process_file task")
    
    # Parse task data
    task_data = json.loads(task['task_data']) if task['task_data'] else {}
    file_data_base64 = task_data.get('file_data')
    
    if not file_data_base64:
        raise ValueError("file_data is required in task_data")
    
    # Decode file data from base64
    file_data = base64.b64decode(file_data_base64)
    
    # Get document info
    documents = db.list_documents_for_rag(rag_id)
    document = None
    for doc in documents:
        if doc['id'] == document_id:
            document = doc
            break
    
    if not document:
        raise ValueError(f"Document {document_id} not found")
    
    filename = document['filename']
    print(f"  Processing file: {filename}")
    
    # Stage 1: Mark as uploading
    db.update_document_status(document_id, 'uploading')
    print(f"    → Uploading to GCS...")
    
    # Get RAG information
    rag_data = db.get_rag(rag_id)
    if not rag_data:
        raise ValueError(f'RAG {rag_id} not found')
    
    # Check if corpus exists (if not, create_rag task is still pending)
    if not rag_data.get('corpus_name'):
        raise ValueError('RAG corpus not yet created. Waiting for create_rag task to complete.')
    
    # Get the first bucket linked to this RAG
    buckets = db.list_buckets_for_rag(rag_id)
    if not buckets:
        # Check if create_rag task is still pending or running
        pending_rag_tasks = db.get_tasks_for_rag(rag_id)
        create_rag_pending = any(
            t['task_type'] == 'create_rag' and t['status'] in ['pending', 'running']
            for t in pending_rag_tasks
        )
        if create_rag_pending:
            raise ValueError('Bucket not yet created. Waiting for create_rag task to complete.')
        else:
            raise ValueError('No bucket linked to this RAG and no create_rag task found')
    
    bucket_data = buckets[0]  # Use the first bucket
    bucket_id = bucket_data['id']
    bucket_uri = bucket_data['bucket_uri']
    gcs_bucket_name = bucket_uri.replace('gs://', '').split('/')[0]
    
    # Upload file to GCS bucket
    storage_client = storage.Client(project=project_id)
    bucket = storage_client.bucket(gcs_bucket_name)
    blob = bucket.blob(filename)
    
    # Determine if file is binary based on task data or filename
    is_binary = task_data.get('is_binary', False)
    if not is_binary:
        # Check by filename extension
        binary_extensions = ('.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx', '.zip', '.rar', '.7z', '.png', '.jpg', '.jpeg', '.gif', '.bmp')
        is_binary = filename.lower().endswith(binary_extensions)
    
    # Determine content type from filename or task data
    source_mime_type = task_data.get('source_mime_type')
    content_type = None
    
    if is_binary:
        # For binary files, use MIME type from source or detect from extension
        # If source is Google Docs but file has .docx extension, use DOCX MIME type
        if source_mime_type == 'application/vnd.google-apps.document' and filename.lower().endswith('.docx'):
            content_type = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        elif source_mime_type and source_mime_type != 'application/vnd.google-apps.document':
            content_type = source_mime_type
        elif filename.lower().endswith('.pdf'):
            content_type = 'application/pdf'
        elif filename.lower().endswith('.docx'):
            content_type = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        elif filename.lower().endswith('.doc'):
            content_type = 'application/msword'
        elif filename.lower().endswith(('.xls', '.xlsx')):
            content_type = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        else:
            # Default for unknown binary files
            content_type = 'application/octet-stream'
        
        # Ensure file_data is bytes for binary files
        if not isinstance(file_data, bytes):
            print(f"    ⚠ Warning: Binary file {filename} is not bytes, converting...")
            file_data = bytes(file_data) if file_data else b''
        
        # Upload binary file with proper content type
        blob.upload_from_string(file_data, content_type=content_type)
        print(f"    ✓ Uploaded binary file with content-type: {content_type}")
    else:
        # For text files, decode bytes to string and set proper content type
        if isinstance(file_data, bytes):
            text_content = file_data.decode('utf-8', errors='replace')
        else:
            text_content = file_data
        
        # Set appropriate content type
        if filename.endswith('.html'):
            content_type = 'text/html; charset=utf-8'
        elif filename.endswith('.csv'):
            content_type = 'text/csv; charset=utf-8'
        else:
            content_type = 'text/plain; charset=utf-8'
        
        blob.upload_from_string(text_content, content_type=content_type)
        print(f"    ✓ Uploaded text file with content-type: {content_type}")
    
    file_uri = f"{bucket_uri}/{filename}"
    
    # Stage 2: Mark as processing (file uploaded, being imported to RAG)
    db.update_document_status(
        document_id, 
        'processing',
        file_uri=file_uri
    )
    print(f"    → Importing to RAG corpus...")
    
    # Create import record
    import_id = db.create_document_import(rag_id=rag_id, bucket_id=bucket_id)
    
    # Import document to Vertex AI RAG
    corpus_name = rag_data['corpus_name']
    vertex_rag.import_files(
        corpus_name=corpus_name,
        paths=[file_uri],
        chunk_size=512,
        chunk_overlap=100
    )
    
    # Update import status
    db.update_import_status(import_id, 'completed', 1)
    
    # Stage 3: Mark as completed
    db.update_document_status(
        document_id, 
        'completed', 
        file_uri=file_uri
    )
    
    print(f"  ✓ File uploaded and imported: {filename}")
    return {'success': True, 'error': None}


def handle_process_clickup(task: dict, db: RAGDatabase, project_id: str) -> Dict:
    """
    Handle ClickUp document fetching task.
    Fetches documents from ClickUp and creates process_file tasks for each document.
    
    Args:
        task: Task dictionary with rag_id and task_data (JSON with clickup parameters)
        db: Database instance
        project_id: Google Cloud project ID
        
    Returns:
        Dictionary with 'success' and 'error' keys
    """
    task_id = task['id']
    rag_id = task['rag_id']
    
    # Parse task data
    task_data = json.loads(task['task_data']) if task['task_data'] else {}
    user_id = task_data.get('user_id')
    clickup_type = task_data.get('clickup_type')  # 'attachment' or 'url'
    placeholder_doc_id = task_data.get('placeholder_doc_id')  # Optional placeholder document ID
    
    print(f"  DEBUG: task_data keys: {list(task_data.keys())}")
    print(f"  DEBUG: placeholder_doc_id from task_data: {placeholder_doc_id}")
    print(f"  DEBUG: task document_id: {task.get('document_id')}")
    
    if not user_id:
        raise ValueError("user_id is required for process_clickup task")
    
    if clickup_type not in ['attachment', 'url']:
        raise ValueError("clickup_type must be 'attachment' or 'url'")
    
    # Also check task document_id as fallback for placeholder
    if not placeholder_doc_id and task.get('document_id'):
        placeholder_doc_id = task.get('document_id')
        print(f"  DEBUG: Using task document_id as placeholder_doc_id: {placeholder_doc_id}")
    
    # Get API token
    api_token = get_clickup_api_token(user_id, db)
    if not api_token:
        raise ValueError("ClickUp API token not found. Please configure your API token.")
    
    # Format description for logging
    if clickup_type == 'url':
        description = task_data.get('url', 'unknown URL')
    else:
        task_id_clickup = task_data.get('task_id', 'unknown')
        description = f"task {task_id_clickup}"
    print(f"  Processing ClickUp {clickup_type}: {description}")
    
    # Fetch documents from ClickUp
    if clickup_type == 'attachment':
        task_id_clickup = task_data.get('task_id')
        attachment_id = task_data.get('attachment_id')
        
        if not task_id_clickup or not attachment_id:
            raise ValueError("task_id and attachment_id are required for clickup_type='attachment'")
        
        fetch_result = fetch_clickup_attachment(api_token, task_id_clickup, attachment_id)
        
        if not fetch_result['success']:
            raise Exception(f"Failed to fetch ClickUp attachment: {fetch_result.get('error', 'Unknown error')}")
        
        # Convert single attachment to list format
        attachments = [{
            'task_id': task_id_clickup,
            'attachment_id': attachment_id,
            'attachment_name': fetch_result['filename'],
            'content': fetch_result['content'],
            'filename': fetch_result['filename'],
            'mime_type': fetch_result.get('mime_type', ''),
            'is_binary': fetch_result.get('is_binary', False)
        }]
        source_url = f"https://app.clickup.com/t/{task_id_clickup}"
        is_wiki = False
        
    else:  # clickup_type == 'url'
        url = task_data.get('url')
        workspace_id = task_data.get('workspace_id')
        page_ids = task_data.get('page_ids')  # Can be None (all pages) or list
        
        if not url:
            raise ValueError("url is required for clickup_type='url'")
        
        fetch_result = fetch_clickup_from_url(api_token, url, None, workspace_id, page_ids)
        
        if not fetch_result['success']:
            raise Exception(f"Failed to fetch ClickUp from URL: {fetch_result.get('error', 'Unknown error')}")
        
        attachments = fetch_result.get('attachments', [])
        if not attachments:
            raise Exception("No attachments found from ClickUp URL")
        
        # Determine source URL - use original URL for wiki, or construct from task_id
        is_wiki = attachments[0].get('is_wiki', False) if attachments else False
        if is_wiki:
            source_url = url
        else:
            task_id_clickup = attachments[0].get('task_id')
            if task_id_clickup:
                source_url = f"https://app.clickup.com/t/{task_id_clickup}"
            else:
                source_url = url
    
    # Handle placeholder: update if single document, delete and create new if multiple
    attachment_count = len(attachments)
    document_ids = []
    
    print(f"    → Processing {attachment_count} attachment(s), placeholder_doc_id: {placeholder_doc_id}")
    
    if placeholder_doc_id and attachment_count == 1:
        # Update placeholder with actual document data
        attachment = attachments[0]
        content = attachment['content']
        filename = attachment['filename']
        mime_type = attachment.get('mime_type', '')
        is_binary = attachment.get('is_binary', False)
        task_id_clickup = attachment.get('task_id')
        att_id = attachment.get('attachment_id')
        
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
        
        # Update placeholder document via SQL
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """UPDATE documents 
                   SET filename = ?, file_size = ?, status = 'pending', source_url = ?
                   WHERE id = ?""",
                (filename, len(file_data), source_url, placeholder_doc_id)
            )
        
        document_id = placeholder_doc_id
        document_ids.append(document_id)
        
        # Encode file data as base64 for storage in task
        file_data_base64 = base64.b64encode(file_data).decode('utf-8')
        
        # Create task_data for process_file task
        process_file_task_data = {
            'file_data': file_data_base64,
            'source': 'clickup',
            'source_url': source_url,
            'source_mime_type': mime_type,
            'is_binary': is_binary
        }
        
        # Add task_id and attachment_id only if not wiki
        if not is_wiki and task_id_clickup and att_id:
            process_file_task_data['task_id'] = task_id_clickup
            process_file_task_data['attachment_id'] = att_id
        elif is_wiki and att_id:
            process_file_task_data['attachment_id'] = att_id
            process_file_task_data['is_wiki'] = True
        
        # Create process_file task for updated placeholder
        db.create_task(
            task_type='process_file',
            rag_id=rag_id,
            document_id=placeholder_doc_id,
            priority=5,
            task_data=json.dumps(process_file_task_data)
        )
        
        print(f"    → Updated placeholder document {placeholder_doc_id} with actual data")
        # Skip creating new documents since we updated the placeholder
        attachments_to_process = []
    else:
        # Delete placeholder if it exists (multiple documents or no placeholder)
        # IMPORTANT: Delete placeholder BEFORE creating new documents to avoid confusion
        if placeholder_doc_id:
            print(f"    → Attempting to delete placeholder document {placeholder_doc_id} before creating {len(attachments)} new document(s)")
            try:
                # Verify placeholder exists before deletion
                placeholder_doc = None
                try:
                    docs = db.list_documents_for_rag(rag_id)
                    placeholder_doc = next((d for d in docs if d['id'] == placeholder_doc_id), None)
                    if placeholder_doc:
                        print(f"    → Found placeholder document: id={placeholder_doc_id}, filename={placeholder_doc.get('filename')}, status={placeholder_doc.get('status')}")
                    else:
                        print(f"    → Placeholder document {placeholder_doc_id} not found in database")
                except Exception as e:
                    print(f"    ⚠ Warning: Failed to verify placeholder existence: {e}")
                
                deleted = db.delete_document(placeholder_doc_id)
                if deleted:
                    print(f"    ✓ Successfully deleted placeholder document {placeholder_doc_id}")
                else:
                    print(f"    ⚠ Warning: Placeholder document {placeholder_doc_id} not found or already deleted (delete returned False)")
            except Exception as e:
                print(f"    ✗ ERROR: Failed to delete placeholder document {placeholder_doc_id}: {e}")
                import traceback
                traceback.print_exc()
                # If deletion fails, we should still try to create new documents
                # The placeholder will remain, but new documents will be created too
        
        # Create new documents for all attachments
        attachments_to_process = attachments
        print(f"    → Will create {len(attachments_to_process)} new document(s)")
    
    # Create documents and process_file tasks for remaining attachments
    created_count = 0
    for attachment in attachments_to_process:
        content = attachment['content']
        filename = attachment['filename']
        mime_type = attachment.get('mime_type', '')
        is_binary = attachment.get('is_binary', False)
        task_id_clickup = attachment.get('task_id')
        att_id = attachment.get('attachment_id')
        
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
        
        # Create pending document
        try:
            document_id = db.create_pending_document(
                filename=filename,
                rag_id=rag_id,
                file_size=len(file_data),
                source_url=source_url
            )
            document_ids.append(document_id)
            created_count += 1
            print(f"    → Created document {document_id}: {filename}")
        except Exception as e:
            print(f"    ✗ Failed to create document for {filename}: {e}")
            continue  # Skip this attachment if document creation fails
        
        # Encode file data as base64 for storage in task
        file_data_base64 = base64.b64encode(file_data).decode('utf-8')
        
        # Create task_data for process_file task
        process_file_task_data = {
            'file_data': file_data_base64,
            'source': 'clickup',
            'source_url': source_url,
            'source_mime_type': mime_type,
            'is_binary': is_binary
        }
        
        # Add task_id and attachment_id only if not wiki
        if not is_wiki and task_id_clickup and att_id:
            process_file_task_data['task_id'] = task_id_clickup
            process_file_task_data['attachment_id'] = att_id
        elif is_wiki and att_id:
            process_file_task_data['attachment_id'] = att_id
            process_file_task_data['is_wiki'] = True
        
        # Create process_file task
        try:
            db.create_task(
                task_type='process_file',
                rag_id=rag_id,
                document_id=document_id,
                priority=5,
                task_data=json.dumps(process_file_task_data)
            )
            print(f"    → Created process_file task for document {document_id}")
        except Exception as e:
            print(f"    ✗ Failed to create process_file task for document {document_id}: {e}")
    
    print(f"  ✓ Created {len(document_ids)} document(s) ({created_count} new) and process_file task(s) for ClickUp {clickup_type}")
    return {'success': True, 'error': None, 'document_ids': document_ids}


# Task handler registry
TASK_HANDLERS = {
    'create_rag': handle_create_rag,
    'process_file': handle_process_file,
    'process_clickup': handle_process_clickup,
}


def process_task(task: dict, db: RAGDatabase, project_id: str, location: str) -> Dict:
    """
    Process a task using the appropriate handler.
    
    Args:
        task: Task dictionary from database
        db: Database instance
        project_id: Google Cloud project ID
        location: Google Cloud location
        
    Returns:
        Dictionary with 'success' and 'error' keys
    """
    task_type = task['task_type']
    
    if task_type not in TASK_HANDLERS:
        raise ValueError(f"Unknown task type: {task_type}")
    
    handler = TASK_HANDLERS[task_type]
    
    # Call handler with appropriate parameters
    if task_type == 'create_rag':
        return handler(task, db, project_id, location)
    elif task_type == 'process_file':
        return handler(task, db, project_id)
    elif task_type == 'process_clickup':
        return handler(task, db, project_id)
    
    return {'success': False, 'error': f'Handler not implemented for task type: {task_type}'}

