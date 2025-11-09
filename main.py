#!/usr/bin/env python3
"""
Vertex AI RAG Chat Application
Simple chat interface for communicating with Google Vertex AI RAG corpora.
"""

import os
import sys
from dotenv import load_dotenv
from rag_client import RAGClient


def load_configuration():
    """Load configuration from .env file."""
    load_dotenv()
    
    api_key = os.getenv('GOOGLE_API_KEY')
    project_id = os.getenv('GOOGLE_CLOUD_PROJECT')
    location = os.getenv('LOCATION')
    model_name = os.getenv('MODEL_NAME', 'gemini-1.5-flash-002')
    
    if not all([api_key, project_id, location]):
        print("Error: Missing required environment variables.")
        print("Please ensure .env file contains:")
        print("  - GOOGLE_API_KEY")
        print("  - GOOGLE_CLOUD_PROJECT")
        print("  - LOCATION")
        sys.exit(1)
    
    return api_key, project_id, location, model_name


def select_rag_corpus(client: RAGClient):
    """
    Display available RAG corpora and let user select one.
    
    Args:
        client: RAGClient instance
        
    Returns:
        Selected corpus name or None
    """
    print("\n" + "="*60)
    print("Loading available RAG corpora...")
    print("="*60)
    
    corpora = client.list_rag_corpora()
    
    if not corpora:
        print("\nNo RAG corpora found in your project.")
        print(f"Project: {client.project_id}")
        print(f"Location: {client.location}")
        return None
    
    print(f"\nFound {len(corpora)} RAG corpus(a):\n")
    
    for i, corpus in enumerate(corpora, 1):
        print(f"{i}. {corpus['display_name']}")
        print(f"   Description: {corpus['description']}")
        print(f"   Resource: {corpus['name']}\n")
    
    while True:
        try:
            choice = input(f"Select RAG corpus (1-{len(corpora)}) or 'q' to quit: ").strip()
            
            if choice.lower() == 'q':
                return None
            
            choice_num = int(choice)
            if 1 <= choice_num <= len(corpora):
                selected = corpora[choice_num - 1]
                print(f"\n✓ Selected: {selected['display_name']}")
                return selected['name']
            else:
                print(f"Please enter a number between 1 and {len(corpora)}")
        except ValueError:
            print("Invalid input. Please enter a number or 'q'")
        except KeyboardInterrupt:
            print("\n\nExiting...")
            return None


def chat_loop(client: RAGClient, corpus_name: str):
    """
    Main chat loop for querying RAG.
    
    Args:
        client: RAGClient instance
        corpus_name: Name of selected RAG corpus
    """
    print("\n" + "="*60)
    print("RAG CHAT INTERFACE")
    print("="*60)
    print("\nCommands:")
    print("  - Type your question to query the RAG")
    print("  - Type 'quit' or 'exit' to end the chat")
    print("  - Type 'clear' to clear the screen")
    print("  - Press Ctrl+C to exit")
    print("\n" + "="*60 + "\n")
    
    while True:
        try:
            # Get user input
            user_query = input("You: ").strip()
            
            if not user_query:
                continue
            
            # Handle commands
            if user_query.lower() in ['quit', 'exit']:
                print("\nThank you for using RAG Chat. Goodbye!")
                break
            
            if user_query.lower() == 'clear':
                os.system('cls' if os.name == 'nt' else 'clear')
                continue
            
            # Query RAG
            print("\nRAG: ", end="", flush=True)
            response = client.query_rag(corpus_name, user_query)
            print(response)
            print()
            
        except KeyboardInterrupt:
            print("\n\nExiting chat...")
            break
        except Exception as e:
            print(f"\nError: {str(e)}\n")


def main():
    """Main application entry point."""
    print("="*60)
    print("VERTEX AI RAG CHAT APPLICATION")
    print("="*60)
    
    # Load configuration
    try:
        api_key, project_id, location, model_name = load_configuration()
    except Exception as e:
        print(f"Configuration error: {str(e)}")
        sys.exit(1)
    
    # Initialize RAG client
    try:
        print(f"\nInitializing connection to Google Cloud...")
        print(f"Project: {project_id}")
        print(f"Location: {location}")
        print(f"Model: {model_name}")
        
        client = RAGClient(project_id, location, api_key, model_name)
        print("✓ Successfully connected to Google Cloud")
        
    except Exception as e:
        print(f"\nError initializing RAG client: {str(e)}")
        sys.exit(1)
    
    # Select RAG corpus
    corpus_name = select_rag_corpus(client)
    
    if not corpus_name:
        print("\nNo corpus selected. Exiting...")
        sys.exit(0)
    
    # Start chat loop
    chat_loop(client, corpus_name)


if __name__ == "__main__":
    main()
