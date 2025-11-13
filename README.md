# HR SaaS FAQ - RAG System

RAG-based chatbot system for answering HR SaaS platform questions using semantic search and LLM-powered responses with automatic provider fallbacks.

## Features

- **Index pipeline**: Pipeline for creation of vector database with embedding from source documents
- **Semantic Search**: Vector-based similarity search using Chroma and OpenAI embeddings
- **Intelligent querying**: Intelligent querying leveraging M1 project (LLM Routing with automatic fallbacks (OpenAI → Claude), privacy protection, performance metrics and logging)
- **Evaluation**: LLM-as-judge evaluation system for RAG quality assessment

## Setup

### Prerequisites

- **Python**: 3.12.\*
- **API Keys**: OpenAI API key (required), Anthropic API key (optional for fallback)

### Installation

1. **Clone the repository** (or navigate to project directory)

2. **Create virtual environment** (using uv):

```bash
uv venv --python 3.12
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
```

3. **Install dependencies**:

```bash
uv pip install -r requirements.txt
```

Or with standard pip:

```bash
pip install -r requirements.txt
```

### Environment Variables

Update the .env.example file with your credentials and save as `.env` file in the project root

## Project Structure

```
project/
├── data/                        # Source and persisted datauto-created)
├── prompts/                     # Project prompts
├── logs/                        # Query and metric logs
├── outputs/                     # Sample outputs with comments
├── reports/                     # Report on project architecture and technical choices
├── src/                         # Code and notebook files
├── .env.example                 # Example of .env file (to be updated with user credentials and renamed)
├── requirements.txt             # Python dependencies
└── README.md                    # This file
```

### File Descriptions

- **`build_index.ipynb`**: Loads FAQ document, chunks it using markdown headers, generates embeddings, and persists to Chroma vector store
- **`query.ipynb`**: Loads vector store, performs similarity search, generates answers via LLM, and evaluates responses
- **`run_query.py`**: Core query engine with provider routing, fallback logic, and metrics tracking (via function and simple CLI interface)
- **`evaluator.py`**: LLM-as-judge evaluator that scores RAG outputs on 0-10 scale
- **`safety.py`**: PII detection and masking for emails, phones, SSNs, credit cards, and IPs
- **`faq_document.md`**: 40 Q&A pairs about HR SaaS platform (3000+ words, structured with markdown headers)
- **`system_prompt.txt`**: Prompt template with `{context}` placeholder for dynamic context injection

## Usage

### 1. Build the Index (First Time Setup)

Open the notebook and run all cells to create the vector store.

Or run all cells programmatically:

```bash
jupyter nbconvert --execute --to notebook --inplace src/build_index.ipynb
```

**What it does:**

- Loads `data/faq_document.md`
- Chunks using `MarkdownHeaderTextSplitter` (splits on headers H1 to H3)
- Generates embeddings using `text-embedding-3-small`
- Stores 40 chunks in `data/chroma_db/`

**Output:**

```
✓ Created new vector store with 40 chunks
```

### 2. Query the System

Note: assumes the index is already built and persisted (by running build_index.ipynb)

#### Option A: Interactive Notebook

Open and run `src/query.ipynb` initial cells to load vector database and create vector store.

For each query run these lines:

```python
query = "What are the security features?"
docs = vectorstore.similarity_search(query, k=3)
response = run_query(query_text=query, docs=docs)

print(response.query)    # Original question
print(response.answer)   # LLM answer
print(response.context)  # Retrieved documents
print(f"Cost: ${response.metrics.cost_usd:.6f}")
```

Note: for efficiency, run_query function does not re-builds the vector store each run, so it needs to be loaded previously.

### Option B: Command Line

Note: for convenience, running run_query.py from CLI (main function) re-builds the vector store each run.

```bash
python src/run_query.py --query "How long does implementation take?"
```

Run help command for additional parameters:

```bash
python src/run_query.py -h
```

### 3. Evaluate Responses

Run evaluation in `query.ipynb`:

```python
from evaluator import evaluate_rag_output
import json

# Load logged queries
with open("../logs/queries.json", "r") as f:
    queries = json.load(f)

# Evaluate a specific query
eval_result = evaluate_rag_output(queries[-1])
print(f"Score: {eval_result['score']}")
print(f"Explanation: {eval_result['explanation']}")
```

The code above evaluates the last query. To evaluate other queries, adjust the arg `queries[-1]`.

### Expected Performance

**Per Query**:

- Latency: 2-6 seconds
- Cost: $0.0001-0.0003 (OpenAI)
- Tokens: 400-600 (depending on retrieved chunks)
- Retrieval time: <100ms

**Evaluation Scores** (typical):

- Good answers: 8-10/10
- Partial answers: 5-7/10
- Hallucinations: 0-4/10

## Known Limitations

### 1. **No Real-time Updates**

- Vector store must be rebuilt manually when FAQ changes
- No incremental updates supported
- **Workaround**: Delete `data/chroma_db` folder and re-run `build_index.ipynb` after updating `faq_document.md`

### 2. **English Only**

- FAQ content and system prompts are English-only
- No multi-language support

## Troubleshooting

### "Vector store not found"

**Solution**: Run `build_index.ipynb` first to create the index

### "Missing API keys"

**Solution**: Check `.env` file exists and contains valid keys

### "Module run_query not found"

**Solution**: Add to Python path:

```python
import sys
sys.path.append('src/')
from run_query import run_query
```

### "All providers failed"

**Solution**: Check API keys are valid and have available quota

### High costs

**Solution**: Reduce `k` value in similarity search (fewer chunks = lower cost)

## Changelog

### v1.0.0 (2025-11-14)

- Initial release
- Index building and query pipelines
- Multi-provider LLM routing system with automatic fallbacks, retry logic, and metrics logging.
- Basic PII handling
- Evaluator
