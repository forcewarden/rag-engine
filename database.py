"""
Database layer for RAG management.
Tracks RAGs, buckets, document imports, and document history.
"""

import sqlite3
import os
import uuid
from datetime import datetime
from typing import List, Dict, Optional, Tuple
from contextlib import contextmanager


class RAGDatabase:
    """SQLite database for tracking RAG resources."""
    
    def __init__(self, db_path: str = "rag_management.db"):
        """
        Initialize database connection.
        
        Args:
            db_path: Path to SQLite database file
        """
        self.db_path = db_path
        self.initialize_database()
    
    @contextmanager
    def get_connection(self):
        """Context manager for database connections."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row  # Enable column access by name
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    
    def initialize_database(self):
        """Create database tables if they don't exist."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # RAGs table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS rags (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    uuid TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL,
                    corpus_name TEXT,
                    description TEXT,
                    user_id INTEGER NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
                    UNIQUE(name, user_id)
                )
            """)
            
            # Add user_id column if it doesn't exist (migration)
            try:
                cursor.execute("ALTER TABLE rags ADD COLUMN user_id INTEGER")
            except sqlite3.OperationalError:
                pass  # Column already exists
            
            # Add uuid column if it doesn't exist (migration)
            try:
                cursor.execute("ALTER TABLE rags ADD COLUMN uuid TEXT")
                # Generate UUIDs for existing records that don't have one
                cursor.execute("SELECT id FROM rags WHERE uuid IS NULL OR uuid = ''")
                rows = cursor.fetchall()
                for row in rows:
                    new_uuid = str(uuid.uuid4())
                    cursor.execute("UPDATE rags SET uuid = ? WHERE id = ?", (new_uuid, row[0]))
            except sqlite3.OperationalError:
                pass  # Column already exists
            
            # Ensure all existing records have UUID (in case some were missed)
            try:
                cursor.execute("SELECT id FROM rags WHERE uuid IS NULL OR uuid = ''")
                rows = cursor.fetchall()
                for row in rows:
                    new_uuid = str(uuid.uuid4())
                    cursor.execute("UPDATE rags SET uuid = ? WHERE id = ?", (new_uuid, row[0]))
            except sqlite3.OperationalError:
                pass
            
            # Add settings column if it doesn't exist (migration)
            try:
                cursor.execute("ALTER TABLE rags ADD COLUMN settings TEXT")
            except sqlite3.OperationalError:
                pass  # Column already exists
            
            # Add is_ready column if it doesn't exist (migration)
            try:
                cursor.execute("ALTER TABLE rags ADD COLUMN is_ready INTEGER DEFAULT 0")
            except sqlite3.OperationalError:
                pass  # Column already exists
            
            # Create indexes
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_rags_user_id ON rags(user_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_rags_uuid ON rags(uuid)")
            
            # Buckets table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS buckets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    bucket_uri TEXT NOT NULL,
                    rag_id INTEGER NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (rag_id) REFERENCES rags (id) ON DELETE CASCADE,
                    UNIQUE(name, rag_id)
                )
            """)
            
            # Document imports table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS document_imports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    rag_id INTEGER NOT NULL,
                    bucket_id INTEGER,
                    import_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    status TEXT DEFAULT 'pending',
                    document_count INTEGER DEFAULT 0,
                    error_message TEXT,
                    FOREIGN KEY (rag_id) REFERENCES rags (id) ON DELETE CASCADE,
                    FOREIGN KEY (bucket_id) REFERENCES buckets (id) ON DELETE SET NULL
                )
            """)
            
            # Documents table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    filename TEXT NOT NULL,
                    file_uri TEXT,
                    rag_id INTEGER NOT NULL,
                    bucket_id INTEGER,
                    upload_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    file_size INTEGER,
                    status TEXT DEFAULT 'pending',
                    import_id INTEGER,
                    error_message TEXT,
                    source_url TEXT,
                    FOREIGN KEY (rag_id) REFERENCES rags (id) ON DELETE CASCADE,
                    FOREIGN KEY (bucket_id) REFERENCES buckets (id) ON DELETE SET NULL,
                    FOREIGN KEY (import_id) REFERENCES document_imports (id) ON DELETE SET NULL
                )
            """)
            
            # Add source_url column if it doesn't exist (migration)
            try:
                cursor.execute("ALTER TABLE documents ADD COLUMN source_url TEXT")
            except sqlite3.OperationalError:
                pass  # Column already exists
            
            # Tasks table for async processing queue
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_type TEXT NOT NULL,
                    rag_id INTEGER NOT NULL,
                    document_id INTEGER,
                    status TEXT DEFAULT 'pending',
                    priority INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    started_at TIMESTAMP,
                    completed_at TIMESTAMP,
                    error_message TEXT,
                    retry_count INTEGER DEFAULT 0,
                    max_retries INTEGER DEFAULT 3,
                    task_data TEXT,
                    FOREIGN KEY (rag_id) REFERENCES rags (id) ON DELETE CASCADE,
                    FOREIGN KEY (document_id) REFERENCES documents (id) ON DELETE CASCADE
                )
            """)
            
            # Users table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    email TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # Google OAuth tokens table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS google_oauth_tokens (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    access_token TEXT NOT NULL,
                    refresh_token TEXT,
                    token_uri TEXT,
                    client_id TEXT,
                    client_secret TEXT,
                    scopes TEXT,
                    expires_at TIMESTAMP,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
                    UNIQUE(user_id)
                )
            """)
            
            # Migration: Convert TEXT user_id to INTEGER if needed
            try:
                # Check if user_id column exists and is TEXT
                cursor.execute("PRAGMA table_info(google_oauth_tokens)")
                columns = cursor.fetchall()
                user_id_col = next((col for col in columns if col[1] == 'user_id'), None)
                
                if user_id_col and user_id_col[2].upper() == 'TEXT':
                    # Create new table with INTEGER user_id
                    cursor.execute("""
                        CREATE TABLE IF NOT EXISTS google_oauth_tokens_new (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            user_id INTEGER NOT NULL,
                            access_token TEXT NOT NULL,
                            refresh_token TEXT,
                            token_uri TEXT,
                            client_id TEXT,
                            client_secret TEXT,
                            scopes TEXT,
                            expires_at TIMESTAMP,
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
                            UNIQUE(user_id)
                        )
                    """)
                    
                    # Copy data: try to convert 'default' to first user ID, or skip if no users
                    cursor.execute("SELECT MIN(id) FROM users")
                    first_user_id = cursor.fetchone()[0]
                    
                    if first_user_id:
                        # Migrate 'default' tokens to first user
                        cursor.execute("""
                            INSERT INTO google_oauth_tokens_new 
                            (user_id, access_token, refresh_token, token_uri, client_id, client_secret, scopes, expires_at, created_at, updated_at)
                            SELECT ?, access_token, refresh_token, token_uri, client_id, client_secret, scopes, expires_at, created_at, updated_at
                            FROM google_oauth_tokens
                            WHERE user_id = 'default'
                        """, (first_user_id,))
                    
                    # Drop old table and rename new one
                    cursor.execute("DROP TABLE google_oauth_tokens")
                    cursor.execute("ALTER TABLE google_oauth_tokens_new RENAME TO google_oauth_tokens")
                    
                    # Create index for user_id
                    cursor.execute("CREATE INDEX IF NOT EXISTS idx_google_oauth_tokens_user_id ON google_oauth_tokens(user_id)")
            except sqlite3.OperationalError as e:
                # Table might not exist or migration already done
                pass
            
            # Create index for user_id (if table already exists)
            try:
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_google_oauth_tokens_user_id ON google_oauth_tokens(user_id)")
            except sqlite3.OperationalError:
                pass
            
            # ClickUp API tokens table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS clickup_api_tokens (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    api_token TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
                    UNIQUE(user_id)
                )
            """)
            
            # API keys table for RAG chat API access
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS api_keys (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    key_hash TEXT NOT NULL UNIQUE,
                    key_preview TEXT NOT NULL,
                    name TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    last_used_at TIMESTAMP,
                    is_active INTEGER DEFAULT 1,
                    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
                )
            """)
            
            # Create indexes for better query performance
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_buckets_rag_id ON buckets(rag_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_documents_rag_id ON documents(rag_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_documents_bucket_id ON documents(bucket_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_documents_status ON documents(status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_document_imports_rag_id ON document_imports(rag_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_tasks_rag_id ON tasks(rag_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_tasks_document_id ON tasks(document_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_api_keys_user_id ON api_keys(user_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_api_keys_key_hash ON api_keys(key_hash)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_api_keys_is_active ON api_keys(is_active)")
            
            conn.commit()
    
    # RAG operations
    def create_rag(self, name: str, user_id: int, corpus_name: Optional[str] = None, description: Optional[str] = None) -> Tuple[int, str]:
        """
        Create a new RAG entry.
        
        Args:
            name: RAG display name
            user_id: User ID who owns this RAG
            corpus_name: Vertex AI corpus resource name
            description: RAG description
            
        Returns:
            Tuple of (ID, UUID) of created RAG
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            rag_uuid = str(uuid.uuid4())
            cursor.execute(
                "INSERT INTO rags (uuid, name, corpus_name, description, user_id) VALUES (?, ?, ?, ?, ?)",
                (rag_uuid, name, corpus_name, description, user_id)
            )
            return cursor.lastrowid, rag_uuid
    
    def get_rag(self, rag_id: int) -> Optional[Dict]:
        """
        Get RAG by ID.
        
        Args:
            rag_id: RAG ID
            
        Returns:
            Dictionary with RAG data or None
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM rags WHERE id = ?", (rag_id,))
            row = cursor.fetchone()
            return dict(row) if row else None
    
    def get_rag_by_uuid(self, rag_uuid: str) -> Optional[Dict]:
        """
        Get RAG by UUID.
        
        Args:
            rag_uuid: RAG UUID
            
        Returns:
            Dictionary with RAG data or None
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM rags WHERE uuid = ?", (rag_uuid,))
            row = cursor.fetchone()
            return dict(row) if row else None
    
    def get_rag_by_name(self, name: str, user_id: int) -> Optional[Dict]:
        """
        Get RAG by name for a specific user.
        
        Args:
            name: RAG name
            user_id: User ID
            
        Returns:
            Dictionary with RAG data or None
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM rags WHERE name = ? AND user_id = ?", (name, user_id))
            row = cursor.fetchone()
            return dict(row) if row else None
    
    def get_rag_by_corpus_name(self, corpus_name: str) -> Optional[Dict]:
        """
        Get RAG by corpus name.
        
        Args:
            corpus_name: Vertex AI corpus resource name
            
        Returns:
            Dictionary with RAG data or None
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM rags WHERE corpus_name = ?", (corpus_name,))
            row = cursor.fetchone()
            return dict(row) if row else None
    
    def list_rags(self, user_id: Optional[int] = None) -> List[Dict]:
        """
        List RAGs for a specific user or all RAGs if user_id is None.
        
        Args:
            user_id: User ID to filter by (optional)
        
        Returns:
            List of dictionaries with RAG data
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            if user_id is not None:
                cursor.execute("SELECT * FROM rags WHERE user_id = ? ORDER BY created_at DESC", (user_id,))
            else:
                cursor.execute("SELECT * FROM rags ORDER BY created_at DESC")
            return [dict(row) for row in cursor.fetchall()]
    
    def update_rag_corpus_name(self, rag_id: int, corpus_name: str) -> bool:
        """
        Update RAG corpus name.
        
        Args:
            rag_id: RAG ID
            corpus_name: Vertex AI corpus resource name
            
        Returns:
            True if updated, False otherwise
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE rags SET corpus_name = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (corpus_name, rag_id)
            )
            return cursor.rowcount > 0
    
    def update_rag(self, rag_id: int, name: Optional[str] = None, description: Optional[str] = None, 
                   settings: Optional[str] = None, is_ready: Optional[int] = None) -> bool:
        """
        Update RAG fields.
        
        Args:
            rag_id: RAG ID
            name: RAG name (optional)
            description: RAG description (optional)
            settings: JSON string with settings (optional)
            is_ready: Ready status (optional)
            
        Returns:
            True if updated, False otherwise
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            updates = []
            params = []
            
            if name is not None:
                updates.append("name = ?")
                params.append(name)
            
            if description is not None:
                updates.append("description = ?")
                params.append(description)
            
            if settings is not None:
                updates.append("settings = ?")
                params.append(settings)
            
            if is_ready is not None:
                updates.append("is_ready = ?")
                params.append(is_ready)
            
            if not updates:
                return False
            
            updates.append("updated_at = CURRENT_TIMESTAMP")
            params.append(rag_id)
            
            query = f"UPDATE rags SET {', '.join(updates)} WHERE id = ?"
            cursor.execute(query, params)
            return cursor.rowcount > 0
    
    def delete_rag(self, rag_id: int) -> bool:
        """
        Delete RAG and all related data.
        
        Args:
            rag_id: RAG ID
            
        Returns:
            True if deleted, False otherwise
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM rags WHERE id = ?", (rag_id,))
            return cursor.rowcount > 0
    
    # Bucket operations
    def add_bucket(self, name: str, bucket_uri: str, rag_id: int) -> int:
        """
        Link a bucket to a RAG.
        
        Args:
            name: Bucket name
            bucket_uri: GCS bucket URI
            rag_id: RAG ID
            
        Returns:
            ID of created bucket entry
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO buckets (name, bucket_uri, rag_id) VALUES (?, ?, ?)",
                (name, bucket_uri, rag_id)
            )
            return cursor.lastrowid
    
    def get_bucket(self, bucket_id: int) -> Optional[Dict]:
        """
        Get bucket by ID.
        
        Args:
            bucket_id: Bucket ID
            
        Returns:
            Dictionary with bucket data or None
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM buckets WHERE id = ?", (bucket_id,))
            row = cursor.fetchone()
            return dict(row) if row else None
    
    def list_buckets_for_rag(self, rag_id: int) -> List[Dict]:
        """
        List all buckets linked to a RAG.
        
        Args:
            rag_id: RAG ID
            
        Returns:
            List of dictionaries with bucket data
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM buckets WHERE rag_id = ? ORDER BY created_at DESC", (rag_id,))
            return [dict(row) for row in cursor.fetchall()]
    
    def delete_bucket(self, bucket_id: int) -> bool:
        """
        Delete bucket link.
        
        Args:
            bucket_id: Bucket ID
            
        Returns:
            True if deleted, False otherwise
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM buckets WHERE id = ?", (bucket_id,))
            return cursor.rowcount > 0
    
    # Document import operations
    def create_document_import(self, rag_id: int, bucket_id: Optional[int] = None) -> int:
        """
        Create a new document import record.
        
        Args:
            rag_id: RAG ID
            bucket_id: Bucket ID (optional)
            
        Returns:
            ID of created import
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO document_imports (rag_id, bucket_id, status) VALUES (?, ?, 'started')",
                (rag_id, bucket_id)
            )
            return cursor.lastrowid
    
    def update_import_status(self, import_id: int, status: str, document_count: int = 0, error_message: Optional[str] = None) -> bool:
        """
        Update document import status.
        
        Args:
            import_id: Import ID
            status: Import status (started, completed, failed)
            document_count: Number of documents imported
            error_message: Error message if failed
            
        Returns:
            True if updated, False otherwise
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """UPDATE document_imports 
                   SET status = ?, document_count = ?, error_message = ? 
                   WHERE id = ?""",
                (status, document_count, error_message, import_id)
            )
            return cursor.rowcount > 0
    
    def list_imports_for_rag(self, rag_id: int) -> List[Dict]:
        """
        List all document imports for a RAG.
        
        Args:
            rag_id: RAG ID
            
        Returns:
            List of dictionaries with import data
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """SELECT di.*, b.name as bucket_name 
                   FROM document_imports di
                   LEFT JOIN buckets b ON di.bucket_id = b.id
                   WHERE di.rag_id = ? 
                   ORDER BY di.import_date DESC""",
                (rag_id,)
            )
            return [dict(row) for row in cursor.fetchall()]
    
    def get_latest_import_date(self, rag_id: int) -> Optional[str]:
        """
        Get the date of the latest document import for a RAG.
        
        Args:
            rag_id: RAG ID
            
        Returns:
            ISO format timestamp or None
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT MAX(import_date) FROM document_imports WHERE rag_id = ? AND status = 'completed'",
                (rag_id,)
            )
            row = cursor.fetchone()
            return row[0] if row and row[0] else None
    
    # Document operations
    def add_document(self, filename: str, file_uri: str, rag_id: int, 
                     bucket_id: Optional[int] = None, file_size: Optional[int] = None,
                     import_id: Optional[int] = None) -> int:
        """
        Add a document record.
        
        Args:
            filename: Document filename
            file_uri: GCS file URI
            rag_id: RAG ID
            bucket_id: Bucket ID (optional)
            file_size: File size in bytes (optional)
            import_id: Import ID (optional)
            
        Returns:
            ID of created document
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """INSERT INTO documents 
                   (filename, file_uri, rag_id, bucket_id, file_size, import_id) 
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (filename, file_uri, rag_id, bucket_id, file_size, import_id)
            )
            return cursor.lastrowid
    
    def list_documents_for_rag(self, rag_id: int) -> List[Dict]:
        """
        List all documents uploaded to a RAG.
        
        Args:
            rag_id: RAG ID
            
        Returns:
            List of dictionaries with document data
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """SELECT d.*, b.name as bucket_name 
                   FROM documents d
                   LEFT JOIN buckets b ON d.bucket_id = b.id
                   WHERE d.rag_id = ? 
                   ORDER BY d.upload_date DESC""",
                (rag_id,)
            )
            return [dict(row) for row in cursor.fetchall()]
    
    def list_documents_for_bucket(self, bucket_id: int) -> List[Dict]:
        """
        List all documents from a specific bucket.
        
        Args:
            bucket_id: Bucket ID
            
        Returns:
            List of dictionaries with document data
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM documents WHERE bucket_id = ? ORDER BY upload_date DESC",
                (bucket_id,)
            )
            return [dict(row) for row in cursor.fetchall()]
    
    def get_document_count(self, rag_id: int) -> int:
        """
        Get total number of documents for a RAG.
        
        Args:
            rag_id: RAG ID
            
        Returns:
            Document count
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM documents WHERE rag_id = ?", (rag_id,))
            return cursor.fetchone()[0]
    
    def delete_document(self, document_id: int) -> bool:
        """
        Delete a document from the database.
        
        Args:
            document_id: Document ID
            
        Returns:
            True if deleted, False otherwise
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM documents WHERE id = ?", (document_id,))
            return cursor.rowcount > 0
    
    # Statistics
    def get_rag_statistics(self, rag_id: int) -> Dict:
        """
        Get statistics for a RAG.
        
        Args:
            rag_id: RAG ID
            
        Returns:
            Dictionary with statistics
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Get document count
            cursor.execute("SELECT COUNT(*) FROM documents WHERE rag_id = ?", (rag_id,))
            doc_count = cursor.fetchone()[0]
            
            # Get bucket count
            cursor.execute("SELECT COUNT(*) FROM buckets WHERE rag_id = ?", (rag_id,))
            bucket_count = cursor.fetchone()[0]
            
            # Get import count
            cursor.execute("SELECT COUNT(*) FROM document_imports WHERE rag_id = ?", (rag_id,))
            import_count = cursor.fetchone()[0]
            
            # Get latest import date
            latest_import = self.get_latest_import_date(rag_id)
            
            # Get total file size
            cursor.execute("SELECT SUM(file_size) FROM documents WHERE rag_id = ?", (rag_id,))
            total_size = cursor.fetchone()[0] or 0
            
            return {
                'document_count': doc_count,
                'bucket_count': bucket_count,
                'import_count': import_count,
                'latest_import_date': latest_import,
                'total_size_bytes': total_size
            }
    
    # Task queue operations
    def create_task(self, task_type: str, rag_id: int, document_id: Optional[int] = None, 
                    priority: int = 0, task_data: Optional[str] = None) -> int:
        """
        Create a new task in the queue.
        
        Args:
            task_type: Type of task ('create_rag', 'process_file')
            rag_id: RAG ID
            document_id: Document ID (for file processing tasks)
            priority: Task priority (higher = more important)
            task_data: JSON string with additional task data
            
        Returns:
            ID of created task
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """INSERT INTO tasks (task_type, rag_id, document_id, priority, task_data, status)
                   VALUES (?, ?, ?, ?, ?, 'pending')""",
                (task_type, rag_id, document_id, priority, task_data)
            )
            return cursor.lastrowid
    
    def get_next_pending_task(self) -> Optional[Dict]:
        """
        Get the next pending task and mark it as running.
        Uses priority and creation time for ordering.
        
        Returns:
            Dictionary with task data or None
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Get highest priority pending task
            cursor.execute(
                """SELECT * FROM tasks 
                   WHERE status = 'pending' 
                   ORDER BY priority DESC, created_at ASC 
                   LIMIT 1"""
            )
            row = cursor.fetchone()
            
            if not row:
                return None
            
            task = dict(row)
            
            # Mark as running
            cursor.execute(
                """UPDATE tasks 
                   SET status = 'running', started_at = CURRENT_TIMESTAMP 
                   WHERE id = ?""",
                (task['id'],)
            )
            
            return task
    
    def get_next_pending_tasks(self, limit: int = 5) -> List[Dict]:
        """
        Get multiple pending tasks and mark them as running.
        Uses priority and creation time for ordering.
        Useful for parallel processing.
        
        Args:
            limit: Maximum number of tasks to retrieve
            
        Returns:
            List of task dictionaries
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Get highest priority pending tasks
            cursor.execute(
                """SELECT * FROM tasks 
                   WHERE status = 'pending' 
                   ORDER BY priority DESC, created_at ASC 
                   LIMIT ?""",
                (limit,)
            )
            rows = cursor.fetchall()
            
            if not rows:
                return []
            
            tasks = [dict(row) for row in rows]
            task_ids = [task['id'] for task in tasks]
            
            # Mark all as running
            placeholders = ','.join('?' * len(task_ids))
            cursor.execute(
                f"""UPDATE tasks 
                   SET status = 'running', started_at = CURRENT_TIMESTAMP 
                   WHERE id IN ({placeholders})""",
                task_ids
            )
            
            return tasks
    
    def update_task_status(self, task_id: int, status: str, error_message: Optional[str] = None):
        """
        Update task status.
        
        Args:
            task_id: Task ID
            status: New status ('running', 'completed', 'failed', 'pending')
            error_message: Error message if failed
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            try:
                if status == 'completed':
                    cursor.execute(
                        """UPDATE tasks 
                           SET status = ?, completed_at = CURRENT_TIMESTAMP, error_message = ?
                           WHERE id = ?""",
                        (status, error_message, task_id)
                    )
                elif status == 'failed':
                    cursor.execute(
                        """UPDATE tasks 
                           SET status = ?, completed_at = CURRENT_TIMESTAMP, error_message = ?, 
                               retry_count = retry_count + 1
                           WHERE id = ?""",
                        (status, error_message, task_id)
                    )
                else:
                    cursor.execute(
                        """UPDATE tasks 
                           SET status = ?, error_message = ?
                           WHERE id = ?""",
                        (status, error_message, task_id)
                    )
            except sqlite3.OperationalError as e:
                # Fallback for older DBs without error_message column
                if 'no such column: error_message' in str(e):
                    if status == 'completed':
                        cursor.execute(
                            """UPDATE tasks 
                               SET status = ?, completed_at = CURRENT_TIMESTAMP
                               WHERE id = ?""",
                            (status, task_id)
                        )
                    elif status == 'failed':
                        cursor.execute(
                            """UPDATE tasks 
                               SET status = ?, completed_at = CURRENT_TIMESTAMP, 
                                   retry_count = retry_count + 1
                               WHERE id = ?""",
                            (status, task_id)
                        )
                    else:
                        cursor.execute(
                            """UPDATE tasks 
                               SET status = ?
                               WHERE id = ?""",
                            (status, task_id)
                        )
                else:
                    raise
    
    def retry_failed_task(self, task_id: int) -> bool:
        """
        Retry a failed task if it hasn't exceeded max retries.
        
        Args:
            task_id: Task ID
            
        Returns:
            True if task was reset to pending, False otherwise
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Check if task can be retried
            cursor.execute(
                "SELECT retry_count, max_retries FROM tasks WHERE id = ?",
                (task_id,)
            )
            row = cursor.fetchone()
            
            if not row:
                return False
            
            retry_count = row[0]
            max_retries = row[1]
            
            if retry_count < max_retries:
                cursor.execute(
                    """UPDATE tasks 
                       SET status = 'pending', started_at = NULL, completed_at = NULL
                       WHERE id = ?""",
                    (task_id,)
                )
                return True
            
            return False
    
    def get_tasks_for_rag(self, rag_id: int) -> List[Dict]:
        """
        Get all tasks for a RAG.
        
        Args:
            rag_id: RAG ID
            
        Returns:
            List of task dictionaries
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """SELECT * FROM tasks 
                   WHERE rag_id = ? 
                   ORDER BY created_at DESC""",
                (rag_id,)
            )
            return [dict(row) for row in cursor.fetchall()]
    
    def get_pending_tasks_count(self, rag_id: Optional[int] = None) -> int:
        """
        Get count of pending tasks.
        
        Args:
            rag_id: RAG ID (optional, if None counts all pending tasks)
            
        Returns:
            Number of pending tasks
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            if rag_id:
                cursor.execute(
                    "SELECT COUNT(*) FROM tasks WHERE rag_id = ? AND status = 'pending'",
                    (rag_id,)
                )
            else:
                cursor.execute("SELECT COUNT(*) FROM tasks WHERE status = 'pending'")
            
            return cursor.fetchone()[0]
    
    def update_document_status(self, document_id: int, status: str, 
                               file_uri: Optional[str] = None, 
                               error_message: Optional[str] = None):
        """
        Update document status and optionally file_uri.
        
        Args:
            document_id: Document ID
            status: New status ('pending', 'uploading', 'processing', 'completed', 'failed')
            file_uri: File URI (optional)
            error_message: Error message if failed
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            try:
                if file_uri:
                    cursor.execute(
                        """UPDATE documents 
                           SET status = ?, file_uri = ?, error_message = ?
                           WHERE id = ?""",
                        (status, file_uri, error_message, document_id)
                    )
                else:
                    cursor.execute(
                        """UPDATE documents 
                           SET status = ?, error_message = ?
                           WHERE id = ?""",
                        (status, error_message, document_id)
                    )
            except sqlite3.OperationalError as e:
                # Fallback for older DBs without error_message column
                if 'no such column: error_message' in str(e):
                    if file_uri:
                        cursor.execute(
                            """UPDATE documents 
                               SET status = ?, file_uri = ?
                               WHERE id = ?""",
                            (status, file_uri, document_id)
                        )
                    else:
                        cursor.execute(
                            """UPDATE documents 
                               SET status = ?
                               WHERE id = ?""",
                            (status, document_id)
                        )
                else:
                    raise
    
    def create_pending_document(self, filename: str, rag_id: int, file_size: int, source_url: Optional[str] = None) -> int:
        """
        Create a document entry with pending status.
        
        Args:
            filename: Document filename
            rag_id: RAG ID
            file_size: File size in bytes
            source_url: Optional source URL if document was fetched from URL
            
        Returns:
            ID of created document
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """INSERT INTO documents (filename, file_uri, rag_id, file_size, status, source_url)
                   VALUES (?, ?, ?, ?, 'pending', ?)""",
                (filename, '', rag_id, file_size, source_url)
            )
            return cursor.lastrowid
    
    # User operations
    def create_user(self, username: str, email: str, password_hash: str) -> int:
        """
        Create a new user.
        
        Args:
            username: Username (must be unique)
            email: Email address (must be unique)
            password_hash: Hashed password
            
        Returns:
            ID of created user
            
        Raises:
            sqlite3.IntegrityError: If username or email already exists
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
                (username, email, password_hash)
            )
            return cursor.lastrowid
    
    def get_user_by_username(self, username: str) -> Optional[Dict]:
        """
        Get user by username.
        
        Args:
            username: Username
            
        Returns:
            Dictionary with user data or None
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM users WHERE username = ?", (username,))
            row = cursor.fetchone()
            return dict(row) if row else None
    
    def get_user_by_email(self, email: str) -> Optional[Dict]:
        """
        Get user by email.
        
        Args:
            email: Email address
            
        Returns:
            Dictionary with user data or None
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM users WHERE email = ?", (email,))
            row = cursor.fetchone()
            return dict(row) if row else None
    
    def get_user_by_id(self, user_id: int) -> Optional[Dict]:
        """
        Get user by ID.
        
        Args:
            user_id: User ID
            
        Returns:
            Dictionary with user data or None
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM users WHERE id = ?", (user_id,))
            row = cursor.fetchone()
            return dict(row) if row else None
    
    # Google OAuth token operations
    def save_google_oauth_token(self, user_id: int, token_data: Dict) -> int:
        """
        Save or update Google OAuth token.
        
        Args:
            user_id: User ID (integer)
            token_data: Dictionary with token information (access_token, refresh_token, etc.)
            
        Returns:
            ID of saved token record
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Use UPSERT (INSERT ... ON CONFLICT DO UPDATE) to handle both insert and update
            # This preserves created_at for existing records
            cursor.execute("""
                INSERT INTO google_oauth_tokens 
                (user_id, access_token, refresh_token, token_uri, client_id, client_secret, scopes, expires_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(user_id) DO UPDATE SET
                    access_token = excluded.access_token,
                    refresh_token = excluded.refresh_token,
                    token_uri = excluded.token_uri,
                    client_id = excluded.client_id,
                    client_secret = excluded.client_secret,
                    scopes = excluded.scopes,
                    expires_at = excluded.expires_at,
                    updated_at = CURRENT_TIMESTAMP
            """, (
                user_id,
                token_data.get('access_token'),
                token_data.get('refresh_token'),
                token_data.get('token_uri'),
                token_data.get('client_id'),
                token_data.get('client_secret'),
                token_data.get('scopes'),
                token_data.get('expires_at')
            ))
            
            # Get the ID of the record (either existing or newly created)
            cursor.execute("SELECT id FROM google_oauth_tokens WHERE user_id = ?", (user_id,))
            result = cursor.fetchone()
            return result[0] if result else cursor.lastrowid
    
    def get_google_oauth_token(self, user_id: int) -> Optional[Dict]:
        """
        Get Google OAuth token for user.
        
        Args:
            user_id: User ID (integer)
            
        Returns:
            Dictionary with token data or None
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM google_oauth_tokens WHERE user_id = ?", (user_id,))
            row = cursor.fetchone()
            return dict(row) if row else None
    
    def delete_google_oauth_token(self, user_id: int) -> bool:
        """
        Delete Google OAuth token for user.
        
        Args:
            user_id: User ID (integer)
            
        Returns:
            True if deleted, False otherwise
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM google_oauth_tokens WHERE user_id = ?", (user_id,))
            return cursor.rowcount > 0
    
    # ClickUp API token operations
    def save_clickup_api_token(self, user_id: int, api_token: str) -> int:
        """
        Save or update ClickUp API token for user.
        
        Args:
            user_id: User ID
            api_token: ClickUp API token
            
        Returns:
            ID of saved token record
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Use UPSERT (INSERT ... ON CONFLICT DO UPDATE) to handle both insert and update
            cursor.execute("""
                INSERT INTO clickup_api_tokens 
                (user_id, api_token, updated_at)
                VALUES (?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(user_id) DO UPDATE SET
                    api_token = excluded.api_token,
                    updated_at = CURRENT_TIMESTAMP
            """, (user_id, api_token))
            
            # Get the ID of the record (either existing or newly created)
            cursor.execute("SELECT id FROM clickup_api_tokens WHERE user_id = ?", (user_id,))
            result = cursor.fetchone()
            return result[0] if result else cursor.lastrowid
    
    def get_clickup_api_token(self, user_id: int) -> Optional[str]:
        """
        Get ClickUp API token for user.
        
        Args:
            user_id: User ID
            
        Returns:
            API token string or None
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT api_token FROM clickup_api_tokens WHERE user_id = ?", (user_id,))
            row = cursor.fetchone()
            return row[0] if row else None
    
    def delete_clickup_api_token(self, user_id: int) -> bool:
        """
        Delete ClickUp API token for user.
        
        Args:
            user_id: User ID
            
        Returns:
            True if deleted, False otherwise
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM clickup_api_tokens WHERE user_id = ?", (user_id,))
            return cursor.rowcount > 0
    
    # API key operations
    def create_api_key(self, user_id: int, key_hash: str, key_preview: str, name: Optional[str] = None) -> int:
        """
        Create a new API key.
        
        Args:
            user_id: User ID
            key_hash: Hashed API key (for storage)
            key_preview: Preview of the key (first 8 chars) for display
            name: Optional name for the key
            
        Returns:
            ID of created API key
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO api_keys (user_id, key_hash, key_preview, name) VALUES (?, ?, ?, ?)",
                (user_id, key_hash, key_preview, name)
            )
            return cursor.lastrowid
    
    def get_api_key_by_hash(self, key_hash: str) -> Optional[Dict]:
        """
        Get API key by hash.
        
        Args:
            key_hash: Hashed API key
            
        Returns:
            Dictionary with API key data or None
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM api_keys WHERE key_hash = ? AND is_active = 1",
                (key_hash,)
            )
            row = cursor.fetchone()
            return dict(row) if row else None
    
    def list_api_keys(self, user_id: int) -> List[Dict]:
        """
        List all API keys for a user.
        
        Args:
            user_id: User ID
            
        Returns:
            List of dictionaries with API key data
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM api_keys WHERE user_id = ? ORDER BY created_at DESC",
                (user_id,)
            )
            return [dict(row) for row in cursor.fetchall()]
    
    def update_api_key_last_used(self, key_id: int) -> bool:
        """
        Update last used timestamp for an API key.
        
        Args:
            key_id: API key ID
            
        Returns:
            True if updated, False otherwise
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE api_keys SET last_used_at = CURRENT_TIMESTAMP WHERE id = ?",
                (key_id,)
            )
            return cursor.rowcount > 0
    
    def delete_api_key(self, key_id: int, user_id: int) -> bool:
        """
        Delete an API key (soft delete by setting is_active = 0).
        
        Args:
            key_id: API key ID
            user_id: User ID (for security check)
            
        Returns:
            True if deleted, False otherwise
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE api_keys SET is_active = 0 WHERE id = ? AND user_id = ?",
                (key_id, user_id)
            )
            return cursor.rowcount > 0
