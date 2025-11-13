import json, os, logging, random, uuid, time, sys
from datetime import datetime, timezone
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any
from enum import Enum
from dotenv import load_dotenv, find_dotenv
from colorama import Fore
from safety import redact_pii
from langchain_core.documents import Document


# Load environment variables from .env file
load_dotenv(find_dotenv(),override=True)

# Change working directory to script location
os.chdir(os.path.dirname(os.path.abspath(__file__)))

# Configure logging
logging.basicConfig(format='%(message)s', level=logging.INFO)
logger = logging.getLogger(__name__)


class ProviderError(Exception):
    """Base exception for provider errors"""
    pass


class QuotaError(ProviderError):
    """Raised when provider quota is exceeded (429, quota limit)"""
    pass


class TransientError(ProviderError):
    """Raised for temporary failures (5xx, timeouts)"""
    pass


@dataclass
class Query:
    """Represents a support ticket"""
    id: uuid.UUID
    text: str
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    @property
    def token_estimate(self) -> int:
        """Rough estimate of tokens (4 chars ≈ 1 token)"""
        return len(self.text) // 4


@dataclass
class ProviderMetrics:
    """Metrics for a single API call"""
    provider: str
    model: str
    tokens_input: int
    tokens_output: int
    tokens_total: int
    latency_ms: float
    cost_usd: float
    success: bool
    error: Optional[str] = None


@dataclass
class SummaryResponse:
    """Structured summary response"""
    query: str
    answer: str
    context: List[Document]
    metrics: ProviderMetrics


class Provider(ABC):
    """Abstract base class for LLM providers"""
    
    def __init__(self, model: str, api_key: str, system_prompt_path: str = "../prompts/system_prompt.txt"):
        self.model = model
        self.api_key = api_key
        self.name = self.__class__.__name__.replace("Provider", "").lower()
        self.system_prompt_template = self._load_prompt_template(system_prompt_path)
    
    def _load_prompt_template(self, path: str) -> str:
        """Reads the system prompt from a file path."""
        try:
            with open(path, 'r') as f:
                return f.read()
        except FileNotFoundError:
            raise FileNotFoundError(f"System prompt file not found at path: {path}")
        except Exception as e:
            raise IOError(f"Error reading system prompt file: {e}")
    
    @abstractmethod
    def _call_api(self, query: Query, docs: List[Document]) -> Dict[str, Any]:
        """Provider-specific API call. Must return JSON dict."""
        pass
    
    def _calculate_cost(self, input_tokens: int, output_tokens: int) -> float:
        """Calculate cost in USD. Override per provider pricing."""
        return 0.0
    
    def answer(self, query: Query, docs: List[Document]) -> SummaryResponse:
        """Run and answer the query using the provider"""
        start_time = time.time()
        
        try:
            result = self._call_api(query, docs)
            latency_ms = (time.time() - start_time) * 1000
            
            # Extract tokens from result
            input_tokens = result.get("usage", {}).get("input_tokens", 0)
            output_tokens = result.get("usage", {}).get("output_tokens", 0)
            cost = self._calculate_cost(input_tokens, output_tokens)
            
            # Parse structured output
            content = result.get("content", {})
            context = result.get("context", {})
            
            metrics = ProviderMetrics(
                provider=self.name,
                model=self.model,
                tokens_input=input_tokens,
                tokens_output=output_tokens,
                tokens_total=input_tokens + output_tokens,
                latency_ms=latency_ms,
                cost_usd=cost,
                success=True
            )
            
            return SummaryResponse(
                query=query.text,
                answer=content,
                context=context,
                metrics=metrics
            )
            
        except Exception as e:
            latency_ms = (time.time() - start_time) * 1000
            metrics = ProviderMetrics(
                provider=self.name,
                model=self.model,
                tokens_input=0,
                tokens_output=0,
                tokens_total=0,
                latency_ms=latency_ms,
                cost_usd=0.0,
                success=False,
                error=str(e)
            )
            logger.error(f"{self.name} error: {e}")
            raise


class OpenAIProvider(Provider):
    """OpenAI adapter - best for structured outputs and JSON mode"""
    
    def __init__(self, api_key: str, model: str = "gpt-4o-mini", system_prompt_path: str = "../prompts/system_prompt.txt"):
        super().__init__(model, api_key, system_prompt_path)
    
    def _call_api(self, query: Query, docs: List[Document]) -> Dict[str, Any]:
        """OpenAI API call with structured outputs"""
        from openai import OpenAI
        
        client = OpenAI(api_key=self.api_key)
        
        # Build context from docs
        context = "\n\n---\n\n".join([doc.page_content for doc in docs])
        
        # Dynamically build the system prompt
        try:
            system_prompt = self.system_prompt_template.format(context=context)
        except KeyError:
            raise ValueError("System prompt template missing the '{context}' placeholder.")
        
        try:
            response = client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": query.text}
                ],
                temperature=0.3,
                max_completion_tokens=256
            )
            
            content = response.choices[0].message.content
            #content = json.loads(content_text)
            
            return {
                "content": content,
                "context": context,
                "usage": {
                    "input_tokens": response.usage.prompt_tokens,
                    "output_tokens": response.usage.completion_tokens
                }
            }
            
        except Exception as e:
            error_msg = str(e)
            if "429" in error_msg or "quota" in error_msg.lower():
                raise QuotaError(f"OpenAI quota exceeded: {error_msg}")
            elif any(code in error_msg for code in ["500", "502", "503", "504"]):
                raise TransientError(f"OpenAI service error: {error_msg}")
            else:
                raise ProviderError(f"OpenAI error: {error_msg}")
    
    def _calculate_cost(self, input_tokens: int, output_tokens: int) -> float:
        # GPT-4o-mini pricing ($0.15 per 1M input, $0.60 per 1M output)
        return (input_tokens * 0.15 / 1_000_000) + (output_tokens * 0.60 / 1_000_000)


class ClaudeProvider(Provider):
    """Claude adapter - for fallback"""
    
    def __init__(self, api_key: str, model: str = "claude-4.5-haiku-20251001", system_prompt_path: str = "../prompts/system_prompt.txt"):
        super().__init__(model, api_key, system_prompt_path)
    
    def _call_api(self, query: Query, docs: List[Document]) -> Dict[str, Any]:
        """Claude API call with JSON mode"""
        from anthropic import Anthropic
        
        client = Anthropic(api_key=self.api_key)
        
        # Build context from docs
        context = "\n\n---\n\n".join([doc.page_content for doc in docs])
        
        # Dynamically build the system prompt
        try:
            system_prompt = self.system_prompt_template.format(context=context)
        except KeyError:
            raise ValueError("System prompt template missing the '{context}' placeholder.")
            
        try:
            response = client.messages.create(
                model=self.model,
                max_tokens=256,
                temperature=0.3,
                messages=[
                    {"role": "user", "content": query.text}
                ],
                system=system_prompt
            )
            
            # Parse JSON from response
            content_text = response.content[0].text
            content = json.loads(content_text)
            
            return {
                "content": content,
                "context": context,
                "usage": {
                    "input_tokens": response.usage.input_tokens,
                    "output_tokens": response.usage.output_tokens
                }
            }
            
        except Exception as e:
            error_msg = str(e)
            if "429" in error_msg or "overloaded" in error_msg.lower():
                raise QuotaError(f"Claude quota exceeded: {error_msg}")
            elif any(code in error_msg for code in ["500", "502", "503", "529"]):
                raise TransientError(f"Claude service error: {error_msg}")
            else:
                raise ProviderError(f"Claude error: {error_msg}")
    
    def _calculate_cost(self, input_tokens: int, output_tokens: int) -> float:
        # Claude Haiku pricing ($1 per 1M input, $5 per 1M output)
        return (input_tokens * 1 / 1_000_000) + (output_tokens * 5.00 / 1_000_000)


class RouterConfig:
    """Configuration for routing and fallback strategy"""
    
    def __init__(
        self,
        primary: str = "openai",
        fallback_chain: Optional[List[str]] = None,
        max_retries: int = 3,
        base_delay: float = 1.0,
        max_delay: float = 32.0,
    ):
        self.primary = primary
        self.fallback_chain = fallback_chain or ["claude"]
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.max_delay = max_delay


class Router:
    """Intelligent router with automatic fallbacks"""
    
    def __init__(self, config: RouterConfig, api_keys: Dict[str, str], system_prompt_path: str = "../prompts/system_prompt.txt"):
        self.config = config
        self.adapters = {
            "openai": OpenAIProvider(api_keys["openai"], system_prompt_path=system_prompt_path),
            "claude": ClaudeProvider(api_keys["claude"], system_prompt_path=system_prompt_path),
        }
        self.metrics_log: List[ProviderMetrics] = []
    
    def _exponential_backoff(self, attempt: int) -> float:
        """Calculate exponential backoff delay"""
        delay = min(
            self.config.base_delay * (2 ** attempt) + random.uniform(0, 1),
            self.config.max_delay
        )
        return delay
    
    def _try_provider(
        self, 
        provider_name: str, 
        query: Query,
        docs: List[Document]
    ) -> Optional[SummaryResponse]:
        """Attempt to answer with a provider"""
        provider = self.adapters[provider_name]
        
        for attempt in range(self.config.max_retries):
            try:
                logger.info(f"Attempt {attempt + 1}/{self.config.max_retries} with {provider_name}")
                response = provider.answer(query, docs)
                self.metrics_log.append(response.metrics)
                logger.info(
                    f"✓ {provider_name} success: {response.metrics.latency_ms:.0f}ms, "
                    f"${response.metrics.cost_usd:.6f}, "
                    f"{response.metrics.tokens_input + response.metrics.tokens_output} tokens"
                )
                return response
                
            except QuotaError as e:
                logger.warning(f"✗ {provider_name} quota exceeded: {e}")
                return None
                
            except TransientError as e:
                if attempt < self.config.max_retries - 1:
                    delay = self._exponential_backoff(attempt)
                    logger.warning(
                        f"✗ {provider_name} transient error: {e}. "
                        f"Retrying in {delay:.1f}s..."
                    )
                    time.sleep(delay)
                else:
                    logger.error(f"✗ {provider_name} failed after {self.config.max_retries} retries")
                    return None
        
        return None
    
    def answer_query(self, query: Query, docs: List[Document]) -> SummaryResponse:
        """Answer query with intelligent fallbacks"""
        logger.info(f"\n{'='*60}")
        logger.info(f"Processing query {query.id}")
        
        # Try primary provider
        response = self._try_provider(self.config.primary, query, docs)
        if response:
            return response
        
        # Fallback chain
        logger.warning(f"Primary provider {self.config.primary} failed, trying fallbacks...")
        for fallback_provider in self.config.fallback_chain:
            if fallback_provider == self.config.primary:
                continue
            
            logger.info(f"→ Falling back to {fallback_provider}")
            response = self._try_provider(fallback_provider, query, docs)
            if response:
                return response
        
        # All providers failed
        raise ProviderError("All providers failed to process query")


# ============================================================================
# RUNNING QUERY PROGRAMMATICALLY
# ============================================================================

def run_query(
    query_text: str,
    docs: List[Document],
    system_prompt_path: str = "../prompts/system_prompt.txt",
    config: Optional[RouterConfig] = None,
    api_keys: Optional[Dict[str, str]] = None
) -> SummaryResponse:
    """
    Run a query programmatically with retrieved documents.
    
    Args:
        query_text: The question to answer
        docs: List of retrieved documents for context
        system_prompt_path: Path to system prompt template file
        config: Router configuration (uses defaults if None)
        api_keys: API keys dict (loads from env if None)
    
    Returns:
        SummaryResponse with query, answer, context, and metrics
    """
    # Use default config if not provided
    if config is None:
        config = RouterConfig(
            primary="openai",
            fallback_chain=["claude"],
            max_retries=3,
        )
    
    # Load API keys from environment if not provided
    if api_keys is None:
        api_keys = {
            "openai": os.getenv("OPENAI_API_KEY"),
            "claude": os.getenv("ANTHROPIC_API_KEY")
        }
    
    # Validate API keys
    missing_keys = [provider for provider, key in api_keys.items() if not key]
    if missing_keys:
        raise ValueError(f"Missing API keys for: {', '.join(missing_keys)}")
    
    # Initialize router with system prompt path
    router = Router(config, api_keys=api_keys, system_prompt_path=system_prompt_path)
    
    # Create query
    query = Query(id=uuid.uuid4(), text=query_text)
    
    # Get answer
    response = router.answer_query(query, docs)
    
    # Log to files
    _log_query_and_metrics(query, response)
    
    return response


def _log_query_and_metrics(query: Query, response: SummaryResponse):
    """Helper to log query and metrics to JSON files"""
    # Log query
    query_log = {
        "timestamp_utc": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()),
        "query_id": str(query.id),
        "query_text": redact_pii(query.text),
        "response": response.answer,
        "context": response.context,
        "provider_used": response.metrics.provider,
        "success": response.metrics.success,
        "error": response.metrics.error
    }
    
    try:
        with open("../logs/queries.json", "r") as f:
            queries = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        queries = []
    
    queries.append(query_log)
    
    os.makedirs("../logs", exist_ok=True)
    with open("../logs/queries.json", "w") as f:
        json.dump(queries, f, indent=2, ensure_ascii=False)
    
    # Log metrics
    metrics_log = {
        "timestamp_utc": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()),
        "query_id": str(query.id),
        "provider": response.metrics.provider,
        "model": response.metrics.model,
        "tokens_input": response.metrics.tokens_input,
        "tokens_output": response.metrics.tokens_output,
        "tokens_total": response.metrics.tokens_total,
        "latency_ms": response.metrics.latency_ms,
        "cost_usd": response.metrics.cost_usd,
        "success": response.metrics.success,
        "error": response.metrics.error
    }
    
    try:
        with open("../logs/metrics.json", "r") as f:
            metrics = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        metrics = []
    
    metrics.append(metrics_log)
    
    os.makedirs("../logs", exist_ok=True)
    with open("../logs/metrics.json", "w") as f:
        json.dump(metrics, f, indent=2)


# ============================================================================
# CLI INTERFACE (kept for backward compatibility)
# ============================================================================

def ask():
    """Interactive CLI mode"""
    config = RouterConfig(primary="openai", fallback_chain=["claude"])
    api_keys = {
        "openai": os.getenv("OPENAI_API_KEY"),
        "claude": os.getenv("ANTHROPIC_API_KEY")
    }
    
    missing_keys = [provider for provider, key in api_keys.items() if not key]
    if missing_keys:
        logger.warning(f"Missing API keys for: {', '.join(missing_keys)}")
        return
    
    router = Router(config, api_keys=api_keys)

    while True:
        user_input = input("Q: ")
        if user_input == "back":
            start()
            break
        
        query = Query(id=uuid.uuid4(), text=redact_pii(user_input))
        
        try:
            # Load vector store and retrieve docs
            from langchain_openai import OpenAIEmbeddings
            from langchain_chroma import Chroma
            
            embeddings = OpenAIEmbeddings(model="text-embedding-3-small")
            vectorstore = Chroma(
                collection_name="faq_collection",
                persist_directory='../data/chroma_db',
                embedding_function=embeddings
            )
            
            # Auto-retrieve docs
            docs = vectorstore.similarity_search(query.text, k=3)
            
            answer = router.answer_query(query, docs=docs)
            print(f"\n✓ Query {query.id} processed successfully")
            print(json.dumps(answer.answer, indent=2))
            print("\nContext:")
            print(json.dumps(answer.context, indent=2))
            
            _log_query_and_metrics(query, answer)
            
        except ProviderError as e:
            print(f"\n✗ Query {query.id} failed: {e}")


def start():
    """Main menu"""
    print(Fore.BLUE + "\nType your question or choose an option:\n" + Fore.RESET)
    print("MENU")
    print("====")
    print("[1] Ask a question")
    print("[2] Exit")
    choice = input("Enter your choice: ")
    
    if choice == "1":
        ask()
    elif choice == "2":
        print("Goodbye!")
        exit()
    else:
        print("Invalid choice")
        start()


def main():
    """Main entry point"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Run queries with LLM providers')
    parser.add_argument('--query', '-q', type=str, help='Query text')
    parser.add_argument('--k', type=int, default=3, help='Number of documents to retrieve')
    parser.add_argument('--vectorstore-path', default='../data/chroma_db', help='Path to vector store')
    args = parser.parse_args()

    if not args.query:
        start()
        return
    
    try:
        # Load vector store and retrieve docs
        from langchain_openai import OpenAIEmbeddings
        from langchain_chroma import Chroma
        
        embeddings = OpenAIEmbeddings(model="text-embedding-3-small")
        vectorstore = Chroma(
            collection_name="faq_collection",
            persist_directory=args.vectorstore_path,
            embedding_function=embeddings
        )
        
        # Auto-retrieve docs
        docs = vectorstore.similarity_search(args.query, k=args.k)
        
        # Run query
        response = run_query(args.query, docs=docs)
        print(json.dumps({
            "query": response.query,
            "answer": response.answer,
            "num_docs": len(docs)
        }, indent=2))
        exit(0)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        exit(1)


if __name__ == "__main__":
    main()