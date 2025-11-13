from openai import OpenAI
import json
from dotenv import load_dotenv, find_dotenv

# Set environment variables
load_dotenv(find_dotenv(),override=True)

client = OpenAI()

def evaluate_rag_output(rag_data: dict, model: str = "gpt-4o-mini") -> dict:
    """
    Evaluate a RAG system output using an LLM.
    
    Args:
        rag_data (dict): {
            "query_text": str,
            "context": [str],
            "response": str
        }
        model (str): OpenAI model name.
    
    Returns:
        dict: {"score": float, "explanation": str}
    """
    query = rag_data.get("query_text", "")
    docs = rag_data.get("context", [])
    answer = rag_data.get("response", "")

    docs_text = "\n\n".join([f"Document {i+1}: {d}" for i, d in enumerate(docs)])
    
    prompt = f"""
            You are an expert evaluator of Retrieval-Augmented Generation (RAG) systems.
            Your job is to rate how well the provided answer addresses the query,
            based **only on the retrieved documents** and assuming them to be accurate.

            Rate on a scale between 0 and 10:
            - 10 = perfectly accurate, comprehensive, and well-grounded in the retrieved docs
            - 5 = partially correct but missing key info or slightly off
            - 0 = completely incorrect or hallucinated
            Provide a short explanation.

            Query:
            {query}

            Retrieved Documents:
            {docs_text}

            Answer:
            {answer}

            Return your output strictly in JSON as:
            {{"score": <number>, "explanation": "<brief reasoning>"}}
            """

    response = client.chat.completions.create(
        model=model,
        messages=[
                {"role": "system", "content": prompt}
                ],
        temperature=0.3, 
        max_completion_tokens=256,
    )

    try:
        result_text = response.choices[0].message.content
        result = json.loads(result_text)
    except Exception as e:
        result = {"score": None, "explanation": f"Failed to parse model response: {e}\n{result_text}"}
    
    return result


# Example usage
if __name__ == "__main__":
    raise RuntimeError("This module is not intended to be run directly.")
