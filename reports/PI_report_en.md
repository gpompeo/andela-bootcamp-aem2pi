# HR SaaS FAQ - RAG System

RAG-based chatbot system for answering HR SaaS platform questions using semantic search and LLM-powered responses with automatic provider fallbacks.

## Features

- **Index pipeline**: Pipeline for creation of vector database with embedding from source documents
- **Semantic Search**: Vector-based similarity search using Chroma and OpenAI embeddings
- **Intelligent querying**: Intelligent querying leveraging M1 project (LLM Routing with automatic fallbacks (OpenAI → Claude), privacy protection, performance metrics and logging)
- **Evaluation**: LLM-as-judge evaluation system for RAG quality assessment

## Project Structure

```
project/
├── data/
│   ├── faq_document.md          # Source FAQ document (40 Q&A pairs)
│   ├── faq_document.txt         # Same source FAQ document in TXT format for experimentation with other chunking techniques
│   └── chroma_db/               # Persisted vector store (auto-created)
├── prompts/
│   └── system_prompt.txt        # System prompt template with {context} placeholder
├── logs/
│   ├── queries.json             # Query logs with responses
│   └── metrics.json             # Performance metrics (tokens, latency, cost)
├── outputs/
│   └── sample_outputs.md        # Sample outputs with comments
├── reports/
|   └── PI_report_en.md          # This file
├── src/
│   ├── build_index.ipynb        # Indexing pipeline
│   |── query.ipynb              # Query and evaluation pipeline
│   ├── run_query.py             # Main RAG query engine
│   ├── evaluator.py             # LLM-based evaluation
│   └── safety.py                # PII detection and redaction
├── .env.example                 # Example of .env file (to be updated with user credentials and renamed)
├── requirements.txt             # Python dependencies
└── README.md                    # Project README file
```

### Key File Descriptions

- **`build_index.ipynb`**: Loads FAQ document, chunks it using markdown headers, generates embeddings, and persists to Chroma vector store
- **`query.ipynb`**: Loads vector store, performs similarity search, generates answers via LLM, and evaluates responses
- **`run_query.py`**: Core RAG engine with provider routing, fallback logic, and metrics tracking (via function and simple CLI interface)
- **`evaluator.py`**: LLM-as-judge evaluator that scores RAG outputs on 0-10 scale
- **`safety.py`**: PII detection and masking for emails, phones, SSNs, credit cards, and IPs
- **`faq_document.md`**: 40 Q&A pairs about HR SaaS platform (3000+ words, structured with markdown headers)
- **`system_prompt.txt`**: Prompt template with `{context}` placeholder for dynamic context injection

## Technical Choices

### Chunking Strategy

**Method**: `MarkdownHeaderTextSplitter` with headers H1 to H3

**Rationale**:

- FAQ structure naturally aligns with semantic boundaries (each Q&A pair)
- Preserves complete question-answer context in single chunks
- No arbitrary splitting that could fragment answers
- 40 chunks from 40 Q&A pairs (perfect 1:1 mapping)

**Alternative considered**: `RecursiveCharacterTextSplitter` - rejected because it would split mid-answer for larger ones unless chunk size set to large value.

### Embedding Model

**Model**: `text-embedding-3-small` (OpenAI)

**Specs**:

- 1536 dimensions
- $0.02 per 1M tokens ($0.01 per 1M tokens if batch)
- Optimized for semantic similarity

**Configuration**: `chunk_size=10` for batch processing cost efficiency

### Vector Store

**Technology**: Chroma with cosine similarity

**Configuration**:

```python
collection_metadata={
    "hnsw:space": "cosine"  # Cosine distance for text similarity
}
```

**Rationale**: The cosine distance measure was selected because it is the most appropriate for retrieval based on semantic meaning (favors vector direction/angle and does not considers magnitude)

**Storage**: File-based persistence at `data/chroma_db/`

### Retrieval Strategy

**Method**: Similarity search with `k=3`

**Rationale**:

- 3 chunks provide sufficient context
- Balances relevance vs. noise
- Cost-efficient (fewer tokens to LLM)
- Given the characteristics of the source documents (FAQ file), a hybrid retrieval approach did not improve the context and would increase latency and system overhead (manage two index and vector stores)

### LLM Configuration

**Model**: OpenAI `gpt-4o-mini` (with fallback to Claude `claude-4.5-haiku`)

- Temperature: 0.3 (low for factual accuracy but not too low as to generate "I don't know" answers)
- Max completion/output tokens: 256 (concise answers)

## Reproducing Metrics

### Run Sample Queries

```bash
# Query 1: Security features
python src/run_query.py --query "What are the security features?"

# Query 2: Implementation timeline
python src/run_query.py --query "How long does implementation take?"

# Query 3: Pricing model
python src/run_query.py --query "How is your platform priced?"
```

### View Logs

Queries are automatically logged to `logs/queries.json`:

```json
{
  "timestamp_utc": "2025-11-11 22:20:14",
  "query_id": "affaf68e-03fe-4661-88c8-345e0b84d112",
  "query_text": "What are the security features?",
  "response": "Data security is our highest priority, and we implement multiple layers of protection to safeguard your sensitive HR information. All data is encrypted in transit using TLS 1.3 protocols and at rest using AES-256 encryption. Our infrastructure is hosted in SOC 2 Type II certified data centers with redundant systems, 24/7 monitoring, and intrusion detection. Access controls are enforced through role-based permissions, ensuring users only see data appropriate to their role. We support single sign-on integration with major identity providers and enforce strong password policies with optional multi-factor authentication. Our platform undergoes regular penetration testing by third-party security firms, and we maintain a bug bounty program to identify potential vulnerabilities. All security patches are applied promptly, and we maintain detailed audit logs of all system access and data changes. Our employees undergo background checks and regular security training, and we maintain strict data handling procedures.",
  "context": "## Security and Compliance  \n### How do you ensure data security?  \nData security is our highest priority, and we implement multiple layers of protection to safeguard your sensitive HR information. All data is encrypted in transit using TLS 1.3 protocols and at rest using AES-256 encryption. Our infrastructure is hosted in SOC 2 Type II certified data centers with redundant systems, 24/7 monitoring, and intrusion detection. Access controls are enforced through role-based permissions, ensuring users only see data appropriate to their role. ...",
  "provider_used": "openai",
  "success": true,
  "error": null
}
```

Metrics are automatically logged to `logs/metrics.json`:

```json
{
  "timestamp_utc": "2025-01-15 10:30:45",
  "query_id": "b1ec359c-efd1-44e5-9ceb-db7b67597107",
  "provider": "openai",
  "model": "gpt-4o-mini",
  "tokens_input": 476,
  "tokens_output": 42,
  "tokens_total": 518,
  "latency_ms": 2063.54,
  "cost_usd": 0.000097,
  "success": true
}
```
