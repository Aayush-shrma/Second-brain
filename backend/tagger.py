import json
import ollama
from backend.config import get_setting

def extract_tags_and_summary(first_500_chars, filename=""):
    """
    Calls local Ollama service to analyze a text snippet and return a structured JSON categorization.
    """
    selected_model = get_setting("selected_model", "llama3.2")
    
    prompt = f"""
Analyze the following text snippet from a file named '{filename}' and categorize it.
Respond ONLY with a valid JSON object. Do NOT include any markdown formatting, no backticks (e.g. ```json), no explanations.

Schema:
{{
  "category": "string (one of: Work, Personal, Finance, Health, Learning, Media, Code, or Other)",
  "topics": ["array of strings (up to 3 key concepts or keywords)"],
  "summary": "string (a concise, descriptive summary of max 12 words)"
}}

Document Content (First 500 chars):
\"\"\"{first_500_chars}\"\"\"
"""
    
    try:
        response = ollama.chat(
            model=selected_model,
            messages=[{"role": "user", "content": prompt}],
            options={"temperature": 0.1} # low temperature for strict format compliance
        )
        response_text = response['message']['content'].strip()
        
        # Clean markdown wrappers if any exist
        if response_text.startswith("```"):
            lines = response_text.splitlines()
            if lines[0].startswith("```"):
                lines = lines[1:]
            if lines[-1].startswith("```"):
                lines = lines[:-1]
            response_text = "\n".join(lines).strip()
            
        tags = json.loads(response_text)
        
        # Standardize category
        category = tags.get("category", "Other")
        valid_categories = ["Work", "Personal", "Finance", "Health", "Learning", "Media", "Code", "Other"]
        if category not in valid_categories:
            category = "Other"
            
        return {
            "category": category,
            "topics": tags.get("topics", []),
            "summary": tags.get("summary", "")[:100] # clamp length
        }
    except Exception as e:
        print(f"Ollama tagging failed for model {selected_model}: {e}")
        # Default safe return
        return {
            "category": "Other",
            "topics": [],
            "summary": ""
        }
