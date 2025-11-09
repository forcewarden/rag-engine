import os
import re
import json
from typing import List, Dict, Optional
from datetime import datetime
from pathlib import Path
import vertexai
from vertexai.preview import rag
from vertexai.generative_models import GenerativeModel
from vertexai.preview.generative_models import Tool
from google.api_core import exceptions
from google.cloud import storage
from google.auth import default
from google.auth.transport.requests import Request
from database import RAGDatabase

try:
    from google import genai
    from google.genai import types
    HAS_GENAI = True
except ImportError:
    HAS_GENAI = False
    print("Warning: google-genai not installed. Using legacy vertexai API.")


class RAGClient:
    
    def __init__(self, project_id: str, location: str, api_key: str, model_name: str = "gemini-1.5-flash-002", db_path: str = "rag_management.db", enable_logging: bool = True, logs_dir: str = "logs"):
        self.project_id = project_id
        self.location = location
        self.model_name = model_name
        self.enable_logging = enable_logging
        self.logs_dir = Path(logs_dir)
        
        if self.enable_logging:
            self.logs_dir.mkdir(parents=True, exist_ok=True)
        
        os.environ['GOOGLE_API_KEY'] = api_key
        
        vertexai.init(project=project_id, location=location)
        
        self.storage_client = storage.Client(project=project_id)
        
        self.db = RAGDatabase(db_path)
    
    def query_rag_with_generation(self, corpus_name: str, query: str, history: Optional[List[Dict]] = None, 
                                  use_google_system_prompt: bool = False, debug_system_prompt: bool = False,
                                  custom_system_prompt: Optional[str] = None, 
                                  top_k: int = 10, enable_reranking: bool = True, temperature: Optional[float] = None) -> Dict:
        try:
            if not HAS_GENAI:
                raise ImportError("google-genai package is required. Please install it with: pip install google-genai")
            
            if HAS_GENAI:
                from google.auth import default
                try:
                    credentials, project = default()
                except Exception as cred_error:
                    pass
                
                try:
                    client = genai.Client(
                        vertexai=True,
                    )
                except Exception as auth_error:
                    raise
                
                # Отримуємо інформацію про джерела з бази даних та визначаємо, чи це загальне питання про теми
                sources_info = ""
                completed_docs_count = 0
                is_general_topic_question = False
                
                # Визначаємо, чи це загальне питання про теми/контент бази
                query_lower = query.lower().strip()
                general_question_keywords = [
                    'what are the main topics',
                    'what topics',
                    'what is in the database',
                    'what is in the knowledge base',
                    'що є в базі',
                    'які основні теми',
                    'які теми',
                    'опиши контент',
                    'describe the content',
                    'summary',
                    'саммарі',
                    'підсумок',
                    'overview',
                    'огляд',
                    'all topics',
                    'всі теми',
                    'main themes',
                    'основні теми'
                ]
                
                is_general_topic_question = any(keyword in query_lower for keyword in general_question_keywords)
                
                try:
                    rag_data = self.db.get_rag_by_corpus_name(corpus_name)
                    if rag_data:
                        rag_id = rag_data['id']
                        documents = self.db.list_documents_for_rag(rag_id)
                        if documents:
                            # Фільтруємо тільки завершені документи
                            completed_docs = [doc for doc in documents if doc.get('status') == 'completed']
                            completed_docs_count = len(completed_docs)
                            if completed_docs:
                                source_names = [doc.get('filename', 'Unknown') for doc in completed_docs]
                                sources_info = f"\n\nAVAILABLE SOURCES:\nYou have access to the following {len(source_names)} document(s) in the knowledge base:\n"
                                for i, source_name in enumerate(source_names, 1):
                                    sources_info += f"{i}. {source_name}\n"
                                sources_info += "\n\nIMPORTANT INSTRUCTIONS:\n- When answering questions, reference these specific documents when citing information.\n- For general questions about topics, themes, or content (e.g., 'What are the main topics?', 'What topics are covered?', 'What is in the database?', 'Що є в базі?', 'Які основні теми?'), summaries (саммарі/summary/підсумок), or overviews, you MUST provide information covering ALL of the above documents, not just the retrieved context.\n- When listing main topics or themes, ensure coverage of topics from ALL available documents listed above."
                                
                                # Якщо це загальне питання про теми, автоматично збільшуємо top_k до кількості всіх документів
                                # Обмежуємо максимальним значенням 100 (обмеження Vertex AI RAG API)
                                if is_general_topic_question and completed_docs_count > top_k:
                                    original_top_k = top_k
                                    top_k = min(completed_docs_count, 100)  # Максимум 100 документів
                                    print(f"📊 Detected general topic question. Increasing top_k from {original_top_k} to {top_k} to cover all {completed_docs_count} document(s).")
                except Exception as sources_error:
                    # Якщо не вдалося отримати інформацію про джерела, продовжуємо без неї
                    pass
                
                if custom_system_prompt:
                    system_instruction_text = custom_system_prompt
                elif use_google_system_prompt:
                    system_instruction_text = None
                else:
                    system_instruction_text = """You are an expert assistant that provides accurate, comprehensive answers based exclusively on retrieved documents from a knowledge base.

CORE PRINCIPLES:
1. Use ONLY information from the retrieved context documents. Never use external knowledge or assumptions.
2. If information is not found in the context, explicitly state "I don't have that information in the provided documents."
3. When the retrieved context is not relevant to the question, clearly indicate this.
4. If multiple documents contain conflicting information, acknowledge the discrepancy and present both perspectives.
5. Always respond in the same language as the user's question.
6. When the user asks general questions about the knowledge base content (such as "What are the main topics?", "What topics are covered?", "What is in the database?", "Що є в базі?", "Які основні теми?"), summaries ("саммарі", "summary", "підсумок"), or overviews of all documents, you MUST provide a comprehensive answer covering ALL available sources listed in the AVAILABLE SOURCES section below, not just the retrieved context.
7. For general questions about topics, themes, or content coverage, reference information from ALL available documents in the knowledge base.

RESPONSE GUIDELINES:
- Be precise, factual, and well-structured
- Cite specific source documents when referencing information
- For complex questions, break down the answer into clear sections
- If a question has multiple parts, address each part systematically
- When providing step-by-step instructions or explanations, use clear formatting
- Maintain a helpful, professional tone
- When asked for a summary of the knowledge base or all documents, structure your response to cover:
  * Main topics and themes across all documents
  * Key information from each document
  * Relationships and connections between different documents
  * Overall scope and coverage of the knowledge base

SPECIAL INSTRUCTIONS FOR GENERAL QUESTIONS AND SUMMARIES:
- If the user asks general questions about the knowledge base (e.g., "What are the main topics?", "What topics are covered?", "What is in the database?", "Що є в базі?", "Які основні теми?", "Опиши контент бази"), summaries ("саммарі", "summary", "підсумок"), or requests an overview of all documents, you MUST provide a comprehensive answer that references information from ALL available source documents listed in the AVAILABLE SOURCES section below
- For questions about topics, themes, or content coverage, use information from ALL available documents, not just what appears in the retrieved context
- Even if not all documents appear in the retrieved context, use your knowledge of the available sources to provide a complete answer
- Structure comprehensive answers by document or by topic, ensuring coverage of all listed sources
- When listing main topics or themes, ensure you cover topics from ALL available documents
- If specific information from a document is not in the retrieved context, you can mention that the document exists in the knowledge base and provide what information is available

QUALITY STANDARDS:
- Prioritize accuracy over completeness
- If uncertain about information, indicate the level of confidence
- Avoid speculation or filling gaps with assumptions
- Present information objectively and neutrally
- For summary requests, aim for comprehensiveness while maintaining accuracy""" + sources_info
                
                contents = []
                
                if history:
                    for i, msg in enumerate(history, 1):
                        role = msg.get('role', msg.get('type', 'user'))
                        if role == 'assistant' or role == 'model':
                            role = 'model'
                        elif role == 'user':
                            role = 'user'
                        else:
                            role = 'user'
                        
                        content = msg.get('content', msg.get('text', ''))
                        if not content or not content.strip():
                            continue
                        
                        contents.append(
                            types.Content(
                                role=role,
                                parts=[
                                    types.Part.from_text(text=content)
                                ]
                            )
                        )
                
                contents.append(
                    types.Content(
                        role="user",
                        parts=[
                            types.Part.from_text(text=query)
                        ]
                    )
                )
                
                if history:
                    print(f"\n📋 RAG Query Structure (matching your example):")
                    print(f"   Model: {self.model_name}")
                    print(f"   Contents count: {len(contents)}")
                    for i, content in enumerate(contents, 1):
                        role = content.role if hasattr(content, 'role') else 'unknown'
                        parts_count = len(content.parts) if hasattr(content, 'parts') else 0
                        print(f"   [{i}] role='{role}', parts={parts_count}")
                    print(f"   Tools: RAG retrieval configured")
                    print("")
                
                rag_retrieval_config = None
                if enable_reranking:
                    try:
                        # Використовуємо Vertex AI Ranking API замість LlmRanker
                        rag_retrieval_config = types.RagRetrievalConfig(
                            topK=top_k,
                            ranking=types.RagRetrievalConfigRanking(
                                rankService=types.RagRetrievalConfigRankingRankService(
                                    modelName=self.model_name
                                )
                            )
                        )
                        if history:
                            print(f"   Reranking: Enabled (Vertex AI Ranking API, model: {self.model_name}, top_k: {top_k})")
                    except (AttributeError, TypeError) as e:
                        print(f"   Warning: RagRetrievalConfig not available ({str(e)}), using default retrieval")
                        rag_retrieval_config = None
                else:
                    try:
                        # Без reranking, тільки topK
                        rag_retrieval_config = types.RagRetrievalConfig(
                            topK=top_k
                        )
                        if history:
                            print(f"   Reranking: Disabled (top_k: {top_k})")
                    except (AttributeError, TypeError) as e:
                        print(f"   Warning: RagRetrievalConfig not available ({str(e)}), using default retrieval")
                        rag_retrieval_config = None
                
                vertex_rag_store_params = {
                    'ragResources': [
                        types.VertexRagStoreRagResource(
                            ragCorpus=corpus_name
                        )
                    ]
                }
                
                if rag_retrieval_config is not None:
                    vertex_rag_store_params['ragRetrievalConfig'] = rag_retrieval_config
                else:
                    # Якщо RagRetrievalConfig не доступний, використовуємо similarityTopK напряму
                    vertex_rag_store_params['similarityTopK'] = top_k
                    if history:
                        print(f"   Using similarityTopK: {top_k}")
                
                tools = [
                    types.Tool(
                        retrieval=types.Retrieval(
                            vertex_rag_store=types.VertexRagStore(**vertex_rag_store_params)
                        )
                    )
                ]
                
                config_kwargs = {
                    'temperature': temperature if temperature is not None else 0.4,
                    'top_p': 0.95,
                    'top_k': 10,
                    'max_output_tokens': 8192,
                    'safety_settings': [
                        types.SafetySetting(
                            category="HARM_CATEGORY_HATE_SPEECH",
                            threshold="OFF"
                        ),
                        types.SafetySetting(
                            category="HARM_CATEGORY_DANGEROUS_CONTENT",
                            threshold="OFF"
                        ),
                        types.SafetySetting(
                            category="HARM_CATEGORY_SEXUALLY_EXPLICIT",
                            threshold="OFF"
                        ),
                        types.SafetySetting(
                            category="HARM_CATEGORY_HARASSMENT",
                            threshold="OFF"
                        )
                    ],
                    'tools': tools,
                    'thinking_config': types.ThinkingConfig(
                        thinking_budget=-1,
                    ),
                }
                
                if system_instruction_text:
                    config_kwargs['system_instruction'] = system_instruction_text
                elif debug_system_prompt:
                    print("\n🔍 DEBUG: Not setting system_instruction - Google RAG will generate one automatically")
                
                generate_content_config = types.GenerateContentConfig(**config_kwargs)
                
                response_text_parts = []
                response_full = None
                
                for chunk in client.models.generate_content_stream(
                    model=self.model_name,
                    contents=contents,
                    config=generate_content_config,
                ):
                    response_full = chunk
                    if chunk.candidates and chunk.candidates[0].content and chunk.candidates[0].content.parts:
                        for part in chunk.candidates[0].content.parts:
                            if hasattr(part, 'text') and part.text:
                                response_text_parts.append(part.text)
                
                response_text = ''.join(response_text_parts)
                
                system_prompt_info = {}
                if debug_system_prompt:
                    system_prompt_info = self._analyze_system_prompt(response_full, generate_content_config)
                
                grounding_info = {}
                retrieved_contexts = []
                
                if response_full and response_full.candidates:
                    candidate = response_full.candidates[0]
                    
                    if hasattr(candidate, 'grounding_metadata') and candidate.grounding_metadata:
                        grounding_metadata = candidate.grounding_metadata
                        grounding_info['has_grounding_metadata'] = True
                        
                        if hasattr(grounding_metadata, 'grounding_chunks') and grounding_metadata.grounding_chunks:
                            for i, chunk in enumerate(grounding_metadata.grounding_chunks, 1):
                                chunk_source = None
                                
                                if hasattr(chunk, 'retrieved_context') and chunk.retrieved_context:
                                    retrieved_ctx = chunk.retrieved_context
                                    
                                    if hasattr(retrieved_ctx, 'source_uri'):
                                        chunk_source = retrieved_ctx.source_uri
                                    elif hasattr(retrieved_ctx, 'uri'):
                                        chunk_source = retrieved_ctx.uri
                                    elif hasattr(retrieved_ctx, 'source'):
                                        chunk_source = retrieved_ctx.source
                                    else:
                                        if hasattr(retrieved_ctx, '__dict__'):
                                            ctx_dict = retrieved_ctx.__dict__
                                            for key in ['source_uri', 'uri', 'source', 'file_uri', 'document_uri']:
                                                if key in ctx_dict:
                                                    chunk_source = ctx_dict[key]
                                                    if chunk_source:
                                                        break
                                
                                if not chunk_source and hasattr(chunk, 'web') and chunk.web:
                                    web = chunk.web
                                    if hasattr(web, 'uri'):
                                        chunk_source = web.uri
                                    elif hasattr(web, '__dict__'):
                                        web_dict = web.__dict__
                                        if 'uri' in web_dict:
                                            chunk_source = web_dict['uri']
                                
                                if not chunk_source:
                                    for attr_name in ['source_uri', 'uri', 'source', 'file_uri', 'document_uri']:
                                        if hasattr(chunk, attr_name):
                                            attr_value = getattr(chunk, attr_name)
                                            if attr_value:
                                                chunk_source = attr_value
                                                break
                                
                                if not chunk_source and hasattr(chunk, '__dict__'):
                                    chunk_dict = chunk.__dict__
                                    for key in ['source_uri', 'uri', 'source', 'file_uri', 'document_uri']:
                                        if key in chunk_dict:
                                            value = chunk_dict[key]
                                            if value:
                                                chunk_source = value
                                                break
                                
                                chunk_text = ''
                                if hasattr(chunk, 'text'):
                                    chunk_text = chunk.text
                                elif hasattr(chunk, 'content'):
                                    chunk_text = chunk.content
                                
                                if chunk_source:
                                    retrieved_contexts.append({
                                        'text': chunk_text,
                                        'source': chunk_source
                                    })
                        
                        if hasattr(grounding_metadata, 'retrieval_metadata') and grounding_metadata.retrieval_metadata:
                            retrieval_metadata = grounding_metadata.retrieval_metadata
                            grounding_info['has_retrieval_metadata'] = True
                            
                            if hasattr(retrieval_metadata, 'retrieval_contexts'):
                                contexts = retrieval_metadata.retrieval_contexts
                                if contexts:
                                    for i, context in enumerate(contexts, 1):
                                        context_text = getattr(context, 'text', '') if hasattr(context, 'text') else ''
                                        context_source = None
                                        for attr_name in ['source_uri', 'source', 'uri', 'document_uri', 'file_uri']:
                                            if hasattr(context, attr_name):
                                                context_source = getattr(context, attr_name)
                                                if context_source:
                                                    break
                                        
                                        if context_source:
                                            retrieved_contexts.append({
                                                'text': context_text,
                                                'source': context_source
                                            })
                
                sources = []
                if retrieved_contexts:
                    seen_sources = set()
                    for ctx in retrieved_contexts:
                        source_uri = ctx.get('source')
                        if source_uri and source_uri not in seen_sources:
                            seen_sources.add(source_uri)
                            display_name = source_uri
                            if source_uri.startswith('gs://'):
                                parts = source_uri.split('/')
                                if len(parts) > 0:
                                    display_name = parts[-1]
                            
                            sources.append({
                                'uri': source_uri,
                                'display_name': display_name
                            })
                
                has_grounding = False
                if response_full:
                    try:
                        if hasattr(response_full, 'debug') and response_full.debug:
                            if hasattr(response_full.debug, 'has_grounding'):
                                has_grounding = bool(response_full.debug.has_grounding)
                    except:
                        pass
                    
                    if not has_grounding and response_full.candidates:
                        try:
                            candidate = response_full.candidates[0]
                            if hasattr(candidate, 'debug') and candidate.debug:
                                if hasattr(candidate.debug, 'has_grounding'):
                                    has_grounding = bool(candidate.debug.has_grounding)
                        except:
                            pass
                    
                    if not has_grounding and len(sources) > 0:
                        has_grounding = True
                
                contexts = [{
                    'text': response_text,
                    'source': "Retrieved from RAG corpus" if retrieved_contexts else None
                }]
                
                result = {
                    'success': True,
                    'contexts': contexts,
                    'sources': sources if has_grounding else [],
                    'error': None,
                    'debug': {
                        'grounding_info': grounding_info,
                        'response_length': len(response_text),
                        'has_grounding': has_grounding,
                        'retrieved_contexts_count': len(retrieved_contexts),
                        'retrieved_contexts': retrieved_contexts[:3]
                    }
                }
                
                if debug_system_prompt and system_prompt_info:
                    result['system_prompt_info'] = system_prompt_info
                
                if self.enable_logging:
                    self._log_rag_response(
                        query=query,
                        corpus_name=corpus_name,
                        history=history,
                        response_full=response_full,
                        response_text=response_text,
                        result=result,
                        config=generate_content_config,
                        contents=contents
                    )
                
                return result
                
        except Exception as e:
            import traceback
            error_msg = str(e)
            error_type = type(e).__name__
            return {
                'success': False,
                'contexts': [],
                'sources': [],
                'error': error_msg,
                'debug': {
                    'exception_type': error_type,
                    'traceback': traceback.format_exc()
                }
            }
    
    def _analyze_system_prompt(self, response_full, config) -> Dict:
        analysis = {
            'config_has_system_instruction': hasattr(config, 'system_instruction') and config.system_instruction is not None,
            'config_system_instruction': getattr(config, 'system_instruction', None),
            'response_analysis': {}
        }
        
        if response_full and response_full.candidates:
            candidate = response_full.candidates[0]
            
            checks = []
            
            if hasattr(candidate, 'metadata'):
                metadata = candidate.metadata
                checks.append(('candidate.metadata', metadata))
                if hasattr(metadata, '__dict__'):
                    for key in metadata.__dict__.keys():
                        if 'system' in key.lower() or 'prompt' in key.lower() or 'instruction' in key.lower():
                            checks.append((f'candidate.metadata.{key}', getattr(metadata, key)))
            
            if hasattr(candidate, 'grounding_metadata') and candidate.grounding_metadata:
                grounding_metadata = candidate.grounding_metadata
                checks.append(('candidate.grounding_metadata', grounding_metadata))
                if hasattr(grounding_metadata, '__dict__'):
                    for key in grounding_metadata.__dict__.keys():
                        if 'system' in key.lower() or 'prompt' in key.lower() or 'instruction' in key.lower():
                            checks.append((f'grounding_metadata.{key}', getattr(grounding_metadata, key)))
            
            if hasattr(response_full, '__dict__'):
                for key in response_full.__dict__.keys():
                    if 'system' in key.lower() or 'prompt' in key.lower() or 'instruction' in key.lower():
                        checks.append((f'response.{key}', getattr(response_full, key)))
            
            analysis['response_analysis'] = {
                'checks_performed': len(checks),
                'findings': []
            }
            
            for location, value in checks:
                try:
                    if value is not None:
                        value_str = str(value)
                        if len(value_str) > 500:
                            value_str = value_str[:500] + "..."
                        analysis['response_analysis']['findings'].append({
                            'location': location,
                            'has_value': True,
                            'value_preview': value_str
                        })
                except Exception as e:
                    analysis['response_analysis']['findings'].append({
                        'location': location,
                        'has_value': True,
                        'error': str(e)
                    })
        
        analysis['summary'] = {
            'system_instruction_provided': analysis['config_has_system_instruction'],
            'system_instruction_source': 'custom' if analysis['config_has_system_instruction'] else 'google_auto_generated',
            'findings_count': len(analysis['response_analysis'].get('findings', []))
        }
        
        return analysis
    
    def _serialize_object(self, obj, max_depth: int = 5, current_depth: int = 0) -> any:
        if current_depth >= max_depth:
            return f"<max_depth_reached: {type(obj).__name__}>"
        
        if obj is None:
            return None
        
        if isinstance(obj, (str, int, float, bool)):
            return obj
        
        if isinstance(obj, dict):
            return {k: self._serialize_object(v, max_depth, current_depth + 1) for k, v in obj.items()}
        
        if isinstance(obj, (list, tuple)):
            return [self._serialize_object(item, max_depth, current_depth + 1) for item in obj]
        
        if hasattr(obj, '__dict__'):
            result = {}
            for key, value in obj.__dict__.items():
                if not key.startswith('_') or key in ['_content', '_parts']:
                    try:
                        result[key] = self._serialize_object(value, max_depth, current_depth + 1)
                    except Exception as e:
                        result[key] = f"<serialization_error: {str(e)}>"
            return result
        
        if hasattr(obj, '__class__'):
            result = {
                '_type': type(obj).__name__,
                '_module': getattr(obj.__class__, '__module__', 'unknown')
            }
            
            common_attrs = ['text', 'content', 'role', 'parts', 'name', 'uri', 'source', 'source_uri']
            for attr in common_attrs:
                if hasattr(obj, attr):
                    try:
                        value = getattr(obj, attr)
                        result[attr] = self._serialize_object(value, max_depth, current_depth + 1)
                    except:
                        pass
            
            try:
                result['_str_repr'] = str(obj)[:500]
            except:
                pass
            
            return result
        
        try:
            return str(obj)
        except:
            return f"<unserializable: {type(obj).__name__}>"
    
    def _log_rag_response(self, query: str, corpus_name: str, history: Optional[List[Dict]], 
                          response_full: any, response_text: str, result: Dict, 
                          config: any, contents: List) -> None:
        try:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            filename = f"rag_response_{timestamp}.json"
            filepath = self.logs_dir / filename
            
            log_data = {
                'timestamp': datetime.now().isoformat(),
                'request': {
                    'query': query,
                    'corpus_name': corpus_name,
                    'model': self.model_name,
                    'history': history,
                    'history_count': len(history) if history else 0,
                    'contents': self._serialize_object(contents, max_depth=10),
                    'config': self._serialize_object(config, max_depth=10),
                },
                'response': {
                    'text': response_text,
                    'text_length': len(response_text),
                    'result': result,
                },
                'full_response_object': self._serialize_object(response_full, max_depth=10),
                'metadata': {
                    'project_id': self.project_id,
                    'location': self.location,
                    'model_name': self.model_name,
                }
            }
            
            if response_full:
                log_data['response_analysis'] = {}
                
                if hasattr(response_full, 'candidates') and response_full.candidates:
                    candidates_data = []
                    for i, candidate in enumerate(response_full.candidates):
                        candidate_data = {
                            'index': i,
                            'candidate': self._serialize_object(candidate, max_depth=10)
                        }
                        
                        if hasattr(candidate, 'content'):
                            candidate_data['content'] = self._serialize_object(candidate.content, max_depth=10)
                        
                        if hasattr(candidate, 'grounding_metadata'):
                            candidate_data['grounding_metadata'] = self._serialize_object(
                                candidate.grounding_metadata, max_depth=10
                            )
                        
                        if hasattr(candidate, 'metadata'):
                            candidate_data['metadata'] = self._serialize_object(candidate.metadata, max_depth=10)
                        
                        if hasattr(candidate, 'finish_reason'):
                            candidate_data['finish_reason'] = getattr(candidate, 'finish_reason', None)
                        
                        if hasattr(candidate, 'safety_ratings'):
                            candidate_data['safety_ratings'] = self._serialize_object(
                                candidate.safety_ratings, max_depth=10
                            )
                        
                        candidates_data.append(candidate_data)
                    
                    log_data['response_analysis']['candidates'] = candidates_data
                
                if hasattr(response_full, '__dict__'):
                    log_data['response_analysis']['response_attributes'] = list(response_full.__dict__.keys())
                
                if hasattr(response_full, 'model'):
                    log_data['response_analysis']['model'] = getattr(response_full, 'model', None)
            
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(log_data, f, indent=2, ensure_ascii=False, default=str)
            
            print(f"\n📝 RAG response logged to: {filepath}")
            
        except Exception as e:
            print(f"\n⚠️  Warning: Failed to log RAG response: {str(e)}")
            import traceback
            traceback.print_exc()
    
    def create_rag_corpus(self, name: str, user_id: int, description: Optional[str] = None, display_name: Optional[str] = None) -> Dict:
        rag_id = None
        bucket_name = None
        corpus_name = None
        
        try:
            corpus_display_name = display_name or name
            corpus = rag.create_corpus(display_name=corpus_display_name, description=description)
            corpus_name = corpus.name
            
            rag_id, rag_uuid = self.db.create_rag(name=name, user_id=user_id, corpus_name=corpus_name, description=description)
            
            sanitized_name = re.sub(r'[^a-z0-9-]', '-', name.lower())
            sanitized_name = re.sub(r'-+', '-', sanitized_name).strip('-')
            timestamp = datetime.now().strftime('%Y%m%d-%H%M%S')
            bucket_name = f"rag-{sanitized_name}-{timestamp}"[:63]
            
            try:
                bucket = self.storage_client.bucket(bucket_name)
                
                bucket_location = self.location.upper()
                
                print(f"Creating bucket '{bucket_name}' in location '{bucket_location}'...")
                bucket = self.storage_client.create_bucket(bucket, location=bucket_location)
                print(f"✓ Bucket '{bucket_name}' created successfully")
            except Exception as bucket_error:
                print(f"✗ Bucket creation failed: {str(bucket_error)}")
                try:
                    self.db.delete_rag(rag_id)
                    print(f"✓ Cleaned up RAG entry from database")
                except Exception as cleanup_error:
                    print(f"✗ Warning: Failed to clean up RAG entry: {str(cleanup_error)}")
                
                return {
                    'success': False,
                    'rag_uuid': None,
                    'corpus_name': corpus_name,
                    'bucket_id': None,
                    'bucket_name': None,
                    'error': f'Bucket creation failed: {str(bucket_error)}. RAG corpus was created in Vertex AI but database entry was removed. Please check GCS permissions and try again.'
                }
            
            bucket_uri = f"gs://{bucket_name}"
            bucket_result = self.add_bucket_to_rag(rag_id, bucket_name, bucket_uri)
            
            if bucket_result['success']:
                print(f"✓ Bucket linked to RAG successfully")
                return {
                    'success': True,
                    'rag_uuid': rag_uuid,
                    'corpus_name': corpus_name,
                    'bucket_id': bucket_result['bucket_id'],
                    'bucket_name': bucket_name,
                    'error': None
                }
            else:
                print(f"✗ Bucket linking failed: {bucket_result['error']}")
                try:
                    self.db.delete_rag(rag_id)
                    print(f"✓ Cleaned up RAG entry from database")
                except Exception as cleanup_error:
                    print(f"✗ Warning: Failed to clean up RAG entry: {str(cleanup_error)}")
                
                return {
                    'success': False,
                    'rag_uuid': None,
                    'corpus_name': corpus_name,
                    'bucket_id': None,
                    'bucket_name': bucket_name,
                    'error': f'Failed to link bucket to RAG: {bucket_result["error"]}'
                }
                
        except Exception as e:
            if rag_id:
                try:
                    self.db.delete_rag(rag_id)
                    print(f"✓ Cleaned up RAG entry from database after error")
                except Exception as cleanup_error:
                    print(f"✗ Warning: Failed to clean up RAG entry: {str(cleanup_error)}")
            
            return {
                'success': False,
                'rag_uuid': None,
                'corpus_name': corpus_name,
                'bucket_id': None,
                'bucket_name': None,
                'error': str(e)
            }
    
    def add_bucket_to_rag(self, rag_id: int, bucket_name: str, bucket_uri: str) -> Dict:
        try:
            rag_data = self.db.get_rag(rag_id)
            if not rag_data:
                return {
                    'success': False,
                    'bucket_id': None,
                    'error': f'RAG with ID {rag_id} not found'
                }
            
            bucket_id = self.db.add_bucket(name=bucket_name, bucket_uri=bucket_uri, rag_id=rag_id)
            
            return {
                'success': True,
                'bucket_id': bucket_id,
                'error': None
            }
        except Exception as e:
            return {
                'success': False,
                'bucket_id': None,
                'error': str(e)
            }
    
    def import_documents_from_bucket(self, rag_id: int, bucket_id: int, file_paths: Optional[List[str]] = None) -> Dict:
        try:
            rag_data = self.db.get_rag(rag_id)
            if not rag_data or not rag_data['corpus_name']:
                return {
                    'success': False,
                    'import_id': None,
                    'document_count': 0,
                    'error': 'RAG or corpus not found'
                }
            
            bucket_data = self.db.get_bucket(bucket_id)
            if not bucket_data:
                return {
                    'success': False,
                    'import_id': None,
                    'document_count': 0,
                    'error': 'Bucket not found'
                }
            
            import_id = self.db.create_document_import(rag_id=rag_id, bucket_id=bucket_id)
            
            corpus_name = rag_data['corpus_name']
            bucket_uri = bucket_data['bucket_uri']
            
            if file_paths:
                imported_count = 0
                for file_path in file_paths:
                    try:
                        full_uri = f"{bucket_uri.rstrip('/')}/{file_path.lstrip('/')}"
                        rag.import_files(
                            corpus_name=corpus_name,
                            paths=[full_uri],
                            chunk_size=512,
                            chunk_overlap=100
                        )
                        
                        filename = file_path.split('/')[-1]
                        self.db.add_document(
                            filename=filename,
                            file_uri=full_uri,
                            rag_id=rag_id,
                            bucket_id=bucket_id,
                            import_id=import_id
                        )
                        imported_count += 1
                    except Exception as e:
                        print(f"Error importing {file_path}: {str(e)}")
                
                self.db.update_import_status(import_id, 'completed', imported_count)
                
                return {
                    'success': True,
                    'import_id': import_id,
                    'document_count': imported_count,
                    'error': None
                }
            else:
                rag.import_files(
                    corpus_name=corpus_name,
                    paths=[bucket_uri],
                    chunk_size=512,
                    chunk_overlap=100
                )
                
                self.db.update_import_status(import_id, 'completed', 0)
                
                return {
                    'success': True,
                    'import_id': import_id,
                    'document_count': 0,
                    'error': None
                }
                
        except Exception as e:
            if 'import_id' in locals():
                self.db.update_import_status(import_id, 'failed', 0, str(e))
            
            return {
                'success': False,
                'import_id': None,
                'document_count': 0,
                'error': str(e)
            }
    
    def get_rag_info(self, rag_id: int) -> Dict:
        try:
            rag_data = self.db.get_rag(rag_id)
            if not rag_data:
                return {
                    'success': False,
                    'error': 'RAG not found'
                }
            
            stats = self.db.get_rag_statistics(rag_id)
            
            return {
                'success': True,
                'rag': rag_data,
                'statistics': stats,
                'error': None
            }
        except Exception as e:
            return {
                'success': False,
                'error': str(e)
            }
    
    def get_rag_documents(self, rag_id: int) -> Dict:
        try:
            documents = self.db.list_documents_for_rag(rag_id)
            
            return {
                'success': True,
                'documents': documents,
                'error': None
            }
        except Exception as e:
            return {
                'success': False,
                'documents': [],
                'error': str(e)
            }
    
    def list_managed_rags(self, user_id: Optional[int] = None) -> Dict:
        try:
            rags = self.db.list_rags(user_id=user_id)
            
            for rag_data in rags:
                stats = self.db.get_rag_statistics(rag_data['id'])
                rag_data['statistics'] = stats
            
            return {
                'success': True,
                'rags': rags,
                'error': None
            }
        except Exception as e:
            return {
                'success': False,
                'rags': [],
                'error': str(e)
            }
    
    def get_rag_buckets(self, rag_id: int) -> Dict:
        try:
            buckets = self.db.list_buckets_for_rag(rag_id)
            
            return {
                'success': True,
                'buckets': buckets,
                'error': None
            }
        except Exception as e:
            return {
                'success': False,
                'buckets': [],
                'error': str(e)
            }
    
    def get_rag_imports(self, rag_id: int) -> Dict:
        try:
            imports = self.db.list_imports_for_rag(rag_id)
            
            return {
                'success': True,
                'imports': imports,
                'error': None
            }
        except Exception as e:
            return {
                'success': False,
                'imports': [],
                'error': str(e)
            }
    
    def upload_file_to_rag(self, rag_id: int, file_data: bytes, filename: str) -> Dict:
        try:
            rag_data = self.db.get_rag(rag_id)
            if not rag_data or not rag_data['corpus_name']:
                return {
                    'success': False,
                    'document_id': None,
                    'import_id': None,
                    'error': 'RAG or corpus not found'
                }
            
            buckets = self.db.list_buckets_for_rag(rag_id)
            if not buckets:
                return {
                    'success': False,
                    'document_id': None,
                    'import_id': None,
                    'error': 'No bucket linked to this RAG'
                }
            
            bucket_data = buckets[0]
            bucket_id = bucket_data['id']
            bucket_uri = bucket_data['bucket_uri']
            gcs_bucket_name = bucket_uri.replace('gs://', '').split('/')[0]
            
            try:
                bucket = self.storage_client.bucket(gcs_bucket_name)
                blob = bucket.blob(filename)
                blob.upload_from_string(file_data)
                file_uri = f"{bucket_uri}/{filename}"
                file_size = len(file_data)
            except Exception as upload_error:
                return {
                    'success': False,
                    'document_id': None,
                    'import_id': None,
                    'error': f'Failed to upload file to bucket: {str(upload_error)}'
                }
            
            import_id = self.db.create_document_import(rag_id=rag_id, bucket_id=bucket_id)
            
            try:
                corpus_name = rag_data['corpus_name']
                rag.import_files(
                    corpus_name=corpus_name,
                    paths=[file_uri],
                    chunk_size=512,
                    chunk_overlap=100
                )
                
                document_id = self.db.add_document(
                    filename=filename,
                    file_uri=file_uri,
                    rag_id=rag_id,
                    bucket_id=bucket_id,
                    file_size=file_size,
                    import_id=import_id
                )
                
                self.db.update_import_status(import_id, 'completed', 1)
                
                return {
                    'success': True,
                    'document_id': document_id,
                    'import_id': import_id,
                    'file_uri': file_uri,
                    'error': None
                }
                
            except Exception as import_error:
                self.db.update_import_status(import_id, 'failed', 0, str(import_error))
                
                return {
                    'success': False,
                    'document_id': None,
                    'import_id': import_id,
                    'error': f'File uploaded but import to RAG failed: {str(import_error)}'
                }
                
        except Exception as e:
            return {
                'success': False,
                'document_id': None,
                'import_id': None,
                'error': str(e)
            }
    
    def delete_document(self, rag_id: int, document_id: int) -> Dict:
        try:
            rag_data = self.db.get_rag(rag_id)
            if not rag_data:
                return {
                    'success': False,
                    'error': 'RAG not found'
                }
            
            corpus_name = rag_data.get('corpus_name')
            
            documents = self.db.list_documents_for_rag(rag_id)
            document = None
            for doc in documents:
                if doc['id'] == document_id:
                    document = doc
                    break
            
            if not document:
                return {
                    'success': False,
                    'error': 'Document not found'
                }
            
            filename = document.get('filename', '')
            
            file_uri = document['file_uri']
            if not file_uri or not file_uri.startswith('gs://'):
                success = self.db.delete_document(document_id)
                if success:
                    return {
                        'success': True,
                        'error': None
                    }
                else:
                    return {
                        'success': False,
                        'error': 'Failed to delete document from database'
                    }
            
            uri_parts = file_uri.replace('gs://', '').split('/', 1)
            if len(uri_parts) < 2:
                return {
                    'success': False,
                    'error': 'Invalid file URI format'
                }
            
            gcs_bucket_name = uri_parts[0]
            blob_name = uri_parts[1]
            
            if corpus_name and document.get('status') == 'completed':
                try:
                    corpus_parts = corpus_name.split('/')
                    if len(corpus_parts) >= 6:
                        project_id = corpus_parts[1]
                        location = corpus_parts[3]
                        corpus_id = corpus_parts[5]
                        
                        rag_file_name = None
                        file_deleted = False
                        remaining_files = []
                        
                        try:
                            rag_files = None
                            try:
                                corpus = rag.get_corpus(name=corpus_name)
                                if hasattr(corpus, 'list_files'):
                                    rag_files = corpus.list_files()
                                elif hasattr(corpus, 'files'):
                                    rag_files = corpus.files
                                elif hasattr(corpus, 'rag_files'):
                                    rag_files = corpus.rag_files
                            except Exception as corpus_error:
                                print(f"Info: Could not get files from corpus object: {str(corpus_error)}")
                            
                            if not rag_files:
                                from googleapiclient.discovery import build
                                from googleapiclient.errors import HttpError
                                
                                credentials, project = default()
                                if not credentials.valid:
                                    credentials.refresh(Request())
                                
                                service = build('aiplatform', 'v1beta1', credentials=credentials)
                                
                                parent = f"projects/{project_id}/locations/{location}/ragCorpora/{corpus_id}"
                                
                                try:
                                    list_response = service.projects().locations().ragCorpora().ragFiles().list(
                                        parent=parent
                                    ).execute()
                                    
                                    if 'ragFiles' in list_response:
                                        rag_files = list_response['ragFiles']
                                except HttpError as http_error:
                                    if 'location' in str(http_error).lower() and 'does not match' in str(http_error):
                                        print(f"Warning: REST API location mismatch for {location}.")
                                        print(f"  This is a known issue with some locations. Trying alternative approach...")
                                        
                                        try:
                                            import requests
                                            from google.auth.transport.requests import Request as AuthRequest
                                            
                                            auth_request = AuthRequest()
                                            credentials.refresh(auth_request)
                                            access_token = credentials.token
                                            
                                            location_endpoint = f"https://{location}-aiplatform.googleapis.com"
                                            url = f"{location_endpoint}/v1beta1/{parent}/ragFiles"
                                            headers = {
                                                'Authorization': f'Bearer {access_token}',
                                                'Content-Type': 'application/json'
                                            }
                                            
                                            response = requests.get(url, headers=headers, timeout=30)
                                            
                                            if response.status_code == 404 or (response.status_code == 400 and 'location' in response.text.lower()):
                                                url = f"https://aiplatform.googleapis.com/v1beta1/{parent}/ragFiles"
                                                response = requests.get(url, headers=headers, timeout=30)
                                            
                                            if response.status_code == 200:
                                                list_response = response.json()
                                                if 'ragFiles' in list_response:
                                                    rag_files = list_response['ragFiles']
                                            elif response.status_code == 404:
                                                print(f"Info: No files found in corpus (may be empty)")
                                            else:
                                                print(f"Warning: HTTP request failed with status {response.status_code}: {response.text}")
                                                try:
                                                    corpus = rag.get_corpus(name=corpus_name)
                                                    if hasattr(corpus, 'files') or hasattr(corpus, 'list_files'):
                                                        print(f"Info: Attempting to get files from corpus object...")
                                                except Exception as corpus_error:
                                                    print(f"Warning: Could not get corpus object: {str(corpus_error)}")
                                        except Exception as http_req_error:
                                            print(f"Warning: Direct HTTP request failed: {str(http_req_error)}")
                                    else:
                                        raise
                            
                            if rag_files:
                                for rag_file in rag_files:
                                    file_name = rag_file.get('name') if isinstance(rag_file, dict) else getattr(rag_file, 'name', None)
                                    file_source = rag_file.get('source', {}) if isinstance(rag_file, dict) else getattr(rag_file, 'source', None)
                                    
                                    if isinstance(file_source, dict):
                                        if 'gcsSource' in file_source:
                                            gcs_source = file_source['gcsSource']
                                            if 'uri' in gcs_source and gcs_source['uri'] == file_uri:
                                                rag_file_name = file_name
                                                break
                                    elif hasattr(file_source, 'gcs_source'):
                                        if hasattr(file_source.gcs_source, 'uri') and file_source.gcs_source.uri == file_uri:
                                            rag_file_name = file_name
                                            break
                                    
                                    if not rag_file_name:
                                        display_name = rag_file.get('displayName') if isinstance(rag_file, dict) else getattr(rag_file, 'display_name', None)
                                        if display_name and (blob_name in display_name or (filename and filename in display_name)):
                                            rag_file_name = file_name
                                            break
                                
                                for rag_file in rag_files:
                                    file_name = rag_file.get('name') if isinstance(rag_file, dict) else getattr(rag_file, 'name', None)
                                    if file_name != rag_file_name:
                                        file_source = rag_file.get('source', {}) if isinstance(rag_file, dict) else getattr(rag_file, 'source', None)
                                        
                                        if isinstance(file_source, dict):
                                            if 'gcsSource' in file_source:
                                                gcs_source = file_source['gcsSource']
                                                if 'uri' in gcs_source:
                                                    remaining_files.append(gcs_source['uri'])
                                        elif hasattr(file_source, 'gcs_source'):
                                            if hasattr(file_source.gcs_source, 'uri'):
                                                remaining_files.append(file_source.gcs_source.uri)
                            
                            if rag_file_name:
                                try:
                                    rag.delete_file(name=rag_file_name)
                                    file_deleted = True
                                    print(f"✓ Removed file from Vertex AI RAG corpus: {file_uri}")
                                    print(f"  File name: {rag_file_name}")
                                    
                                    if remaining_files:
                                        try:
                                            rag.import_files(
                                                corpus_name=corpus_name,
                                                paths=remaining_files[:1],
                                                chunk_size=512,
                                                chunk_overlap=100
                                            )
                                            print(f"  → Triggered index rebuild by re-importing files")
                                        except Exception as rebuild_error:
                                            print(f"Warning: Could not trigger index rebuild: {str(rebuild_error)}")
                                            print(f"  Index should rebuild automatically, but may take 10-15 minutes")
                                    else:
                                        print(f"  → Corpus is now empty, index will be cleared automatically")
                                    
                                    print(f"  → IMPORTANT: Index rebuild may take 5-15 minutes to complete")
                                    print(f"  → RAG queries may still return deleted content until rebuild completes")
                                        
                                except Exception as delete_error:
                                    print(f"Warning: Failed to delete file from corpus using rag.delete_file(): {str(delete_error)}")
                                    import traceback
                                    print(f"  Traceback: {traceback.format_exc()}")
                            else:
                                print(f"Warning: Could not find file in corpus to remove. File URI: {file_uri}")
                                print(f"  This may be okay if the file was never imported or already removed.")
                                print(f"  File will be removed from GCS, but may remain in corpus.")
                                
                        except Exception as api_error:
                            print(f"Warning: Error removing file from corpus: {str(api_error)}")
                            import traceback
                            print(f"  Traceback: {traceback.format_exc()}")
                    else:
                        print(f"Warning: Invalid corpus_name format: {corpus_name}")
                except Exception as corpus_error:
                    print(f"Warning: Error accessing corpus for file removal: {str(corpus_error)}")
                    import traceback
                    print(f"  Traceback: {traceback.format_exc()}")
            
            try:
                bucket = self.storage_client.bucket(gcs_bucket_name)
                blob = bucket.blob(blob_name)
                blob.delete()
                print(f"✓ Deleted file from GCS: {file_uri}")
            except Exception as delete_error:
                print(f"Warning: Failed to delete file from GCS: {str(delete_error)}")
            
            success = self.db.delete_document(document_id)
            
            if success:
                return {
                    'success': True,
                    'error': None
                }
            else:
                return {
                    'success': False,
                    'error': 'Failed to delete document from database'
                }
                
        except Exception as e:
            return {
                'success': False,
                'error': str(e)
            }
    
    def delete_rag(self, rag_id: int) -> Dict:
        try:
            rag_data = self.db.get_rag(rag_id)
            if not rag_data:
                return {
                    'success': False,
                    'error': 'RAG not found'
                }
            
            corpus_name = rag_data.get('corpus_name')
            
            if corpus_name:
                try:
                    corpus = rag.get_corpus(name=corpus_name)
                    corpus.delete()
                    print(f"✓ Deleted corpus from Vertex AI: {corpus_name}")
                except Exception as corpus_error:
                    print(f"Warning: Failed to delete corpus from Vertex AI: {str(corpus_error)}")
            
            buckets = self.db.list_buckets_for_rag(rag_id)
            
            for bucket_data in buckets:
                bucket_name = bucket_data['name']
                try:
                    bucket = self.storage_client.bucket(bucket_name)
                    
                    blobs = bucket.list_blobs()
                    for blob in blobs:
                        try:
                            blob.delete()
                        except Exception as blob_error:
                            print(f"Warning: Failed to delete blob {blob.name}: {str(blob_error)}")
                    
                    try:
                        bucket.delete()
                        print(f"✓ Deleted GCS bucket: {bucket_name}")
                    except Exception as bucket_error:
                        print(f"Warning: Failed to delete bucket {bucket_name}: {str(bucket_error)}")
                except Exception as bucket_list_error:
                    print(f"Warning: Failed to list/delete bucket {bucket_name}: {str(bucket_list_error)}")
            
            success = self.db.delete_rag(rag_id)
            
            if success:
                return {
                    'success': True,
                    'error': None
                }
            else:
                return {
                    'success': False,
                    'error': 'Failed to delete RAG from database'
                }
        except Exception as e:
            return {
                'success': False,
                'error': str(e)
            }
