#!/usr/bin/env python3
"""
Background worker for processing async tasks.
Processes RAG creation and file upload/import tasks from the queue.
Now with multi-threaded processing and decoupled business logic.
"""

import os
import sys
import time
import json
import traceback
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dotenv import load_dotenv
from database import RAGDatabase
from task_handlers import process_task

# Load environment
load_dotenv()

# Configuration
WORKER_SLEEP_SECONDS = 2  # Time to wait when no tasks are available
MAX_ERRORS_BEFORE_EXIT = 10  # Exit worker after this many consecutive errors
MAX_WORKER_THREADS = 5  # Maximum number of parallel workers
MAX_TASKS_PER_BATCH = 5  # Maximum tasks to fetch per iteration


class TaskWorker:
    """Worker that processes tasks from the database queue using multi-threading."""
    
    def __init__(self, max_threads: int = MAX_WORKER_THREADS):
        """
        Initialize worker with database and configuration.
        
        Args:
            max_threads: Maximum number of parallel worker threads
        """
        self.db = RAGDatabase()
        self.max_threads = max_threads
        
        # Get configuration from environment
        self.project_id = os.getenv('GOOGLE_CLOUD_PROJECT')
        self.location = os.getenv('LOCATION')
        api_key = os.getenv('GOOGLE_API_KEY')
        model_name = os.getenv('MODEL_NAME', 'gemini-1.5-flash-002')
        
        if not all([api_key, self.project_id, self.location]):
            raise ValueError("Missing required environment variables")
        
        # Initialize Vertex AI (required for handlers)
        import vertexai
        os.environ['GOOGLE_API_KEY'] = api_key
        vertexai.init(project=self.project_id, location=self.location)
        
        # Synchronization locks for RAG operations
        # Vertex AI doesn't allow concurrent operations on the same RAG corpus
        self.rag_locks = defaultdict(threading.Lock)
        self.locks_lock = threading.Lock()  # Lock for managing rag_locks dict
        
        self.consecutive_errors = 0
        
        print(f"Worker initialized:")
        print(f"  Project: {self.project_id}")
        print(f"  Location: {self.location}")
        print(f"  Database: {self.db.db_path}")
        print(f"  Max threads: {self.max_threads}")
        print(f"  Max tasks per batch: {MAX_TASKS_PER_BATCH}")
        print(f"  RAG synchronization: Enabled (prevents concurrent operations on same RAG)")
    
    def run(self):
        """Main worker loop - process tasks continuously using thread pool."""
        print("\n" + "="*60)
        print("WORKER STARTED")
        print("="*60)
        print("Press Ctrl+C to stop the worker\n")
        
        try:
            with ThreadPoolExecutor(max_workers=self.max_threads) as executor:
                while True:
                    try:
                        # Get multiple pending tasks
                        tasks = self.db.get_next_pending_tasks(limit=MAX_TASKS_PER_BATCH)
                        
                        if tasks:
                            self.consecutive_errors = 0  # Reset error counter
                            print(f"\n→ Found {len(tasks)} task(s) to process")
                            
                            # Submit all tasks to thread pool
                            future_to_task = {
                                executor.submit(self.process_task_safe, task): task
                                for task in tasks
                            }
                            
                            # Process completed tasks
                            for future in as_completed(future_to_task):
                                task = future_to_task[future]
                                try:
                                    result = future.result()
                                    if not result.get('success'):
                                        print(f"  ✗ Task {task['id']} completed with errors")
                                except Exception as e:
                                    print(f"  ✗ Task {task['id']} raised exception: {str(e)}")
                        else:
                            # No tasks available, sleep
                            time.sleep(WORKER_SLEEP_SECONDS)
                    
                    except KeyboardInterrupt:
                        print("\n\nWorker stopped by user")
                        break
                    
                    except Exception as e:
                        self.consecutive_errors += 1
                        print(f"\n✗ Unexpected error: {str(e)}")
                        traceback.print_exc()
                        
                        if self.consecutive_errors >= MAX_ERRORS_BEFORE_EXIT:
                            print(f"\n✗ Too many consecutive errors ({self.consecutive_errors}), exiting...")
                            break
                        
                        # Sleep before retrying
                        time.sleep(WORKER_SLEEP_SECONDS)
        
        finally:
            print("\n" + "="*60)
            print("WORKER STOPPED")
            print("="*60)
    
    def get_rag_lock(self, rag_id: int) -> threading.Lock:
        """
        Get or create a lock for a specific RAG ID.
        Ensures thread-safe access to the locks dictionary.
        
        Args:
            rag_id: RAG ID
            
        Returns:
            Lock object for this RAG
        """
        with self.locks_lock:
            if rag_id not in self.rag_locks:
                self.rag_locks[rag_id] = threading.Lock()
            return self.rag_locks[rag_id]
    
    def process_task_safe(self, task: dict):
        """
        Safely process a single task with RAG-level synchronization.
        
        For tasks that modify RAG corpus (like process_file), we need to ensure
        that only one task per RAG is processed at a time, since Vertex AI doesn't
        allow concurrent operations on the same corpus.
        
        Args:
            task: Task dictionary from database
        """
        task_id = task['id']
        task_type = task['task_type']
        rag_id = task['rag_id']
        
        # Determine if this task type requires RAG-level synchronization
        # process_file requires sync because it imports to RAG corpus
        # create_rag could also benefit from sync, but it's less critical
        requires_rag_lock = task_type in ['process_file', 'create_rag']
        
        if requires_rag_lock:
            rag_lock = self.get_rag_lock(rag_id)
            print(f"  → Waiting for RAG {rag_id} lock for task {task_id} ({task_type})")
            with rag_lock:
                print(f"  → Acquired RAG {rag_id} lock, processing task {task_id} ({task_type})")
                return self._process_task_internal(task)
        else:
            # For tasks that don't require RAG sync, process directly
            return self._process_task_internal(task)
    
    def _process_task_internal(self, task: dict):
        """
        Internal method to process a task (called with lock held if needed).
        
        Args:
            task: Task dictionary from database
        """
        task_id = task['id']
        task_type = task['task_type']
        rag_id = task['rag_id']
        
        try:
            # Use handler to process task (business logic is decoupled)
            result = process_task(
                task=task,
                db=self.db,
                project_id=self.project_id,
                location=self.location
            )
            
            if result.get('success'):
                # Mark task as completed
                self.db.update_task_status(task_id, 'completed')
                print(f"  ✓ Task {task_id} completed successfully")
            else:
                error_message = result.get('error', 'Unknown error')
                raise Exception(error_message)
        
        except Exception as e:
            error_message = str(e)
            print(f"  ✗ Task {task_id} failed: {error_message}")
            
            # Check if this is a "waiting" error (bucket/corpus not ready yet)
            is_waiting_error = any(keyword in error_message.lower() for keyword in [
                'waiting for',
                'not yet created',
                'bucket not yet created',
                'corpus not yet created'
            ])
            
            if is_waiting_error:
                # For waiting errors, don't increment retry_count, just reschedule
                print(f"    → Task {task_id} needs to wait, will retry later")
                # Reset to pending without incrementing retry_count
                # Update created_at to delay retry (add 5 seconds to prevent immediate retry)
                self.db.update_task_status(task_id, 'pending', error_message)
                # Reset started_at and update created_at to delay immediate retry
                with self.db.get_connection() as conn:
                    cursor = conn.cursor()
                    # Set created_at to now to delay retry (tasks are ordered by created_at ASC)
                    cursor.execute(
                        "UPDATE tasks SET started_at = NULL, created_at = CURRENT_TIMESTAMP WHERE id = ?",
                        (task_id,)
                    )
            else:
                # For other errors, use normal retry logic
                self.db.update_task_status(task_id, 'failed', error_message)
                
                # Try to retry the task
                if self.db.retry_failed_task(task_id):
                    print(f"    → Task {task_id} will be retried")
                else:
                    print(f"    → Task {task_id} exceeded max retries")
            
            return {'success': False, 'error': error_message}
        
        return {'success': True, 'error': None}


def main():
    """Main entry point."""
    try:
        # Allow override of max threads via environment variable
        max_threads = int(os.getenv('WORKER_MAX_THREADS', MAX_WORKER_THREADS))
        worker = TaskWorker(max_threads=max_threads)
        worker.run()
    except ValueError as e:
        print(f"Configuration error: {str(e)}")
        sys.exit(1)
    except Exception as e:
        print(f"Fatal error: {str(e)}")
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
