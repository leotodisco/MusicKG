import wikipedia
import json
import logging
from settings import settings
import openai
from openai import OpenAI

# Configure logging
logging.basicConfig(level=logging.INFO)

def search_wikipedia(artist_name):
    """
    Search Wikipedia for an artist, handling disambiguation by prioritizing music-related terms.
    """
    keywords = ["musician", "rapper", "singer", "band", "group", "songwriter"]
    
    try:
        logging.info(f"Searching Wikipedia for: {artist_name}")
        
        # 1. Try fetching the page directly
        try:
            # First try exact match or auto-suggest
            page = wikipedia.page(artist_name, auto_suggest=False)
            logging.info(f"Retrieved Wikipedia page: {page.title}")
            return page.content
            
        except wikipedia.exceptions.DisambiguationError as e:
            logging.warning(f"Disambiguation encountered for '{artist_name}'. Options: {e.options[:5]}...")
            
            # Filter options that contain any of the keywords (case-insensitive)
            # We look for options like "Drake (musician)" or "Drake (rapper)"
            matches = []
            for option in e.options:
                if any(keyword in option.lower() for keyword in keywords):
                    matches.append(option)
            
            if matches:
                # Pick the first music-related match
                best_match = matches[0]
                logging.info(f"Resolved disambiguation to: {best_match}")
                page = wikipedia.page(best_match, auto_suggest=False)
                return page.content
            else:
                logging.warning(f"No music-related disambiguation options found for {artist_name}.")
                return None

        except wikipedia.exceptions.PageError:
            # 2. If page not found, try searching with keywords appended
            logging.info(f"Page not found for '{artist_name}'. Trying with keywords...")
            for keyword in ["musician", "band", "rapper"]:
                try:
                    query = f"{artist_name} ({keyword})"
                    page = wikipedia.page(query, auto_suggest=False)
                    logging.info(f"Retrieved Wikipedia page via fallback: {page.title}")
                    return page.content
                except (wikipedia.exceptions.PageError, wikipedia.exceptions.DisambiguationError):
                    continue
            
            logging.warning(f"Exhausted all search attempts for {artist_name}")
            return None

    except Exception as e:
        logging.error(f"Error fetching Wikipedia data: {e}")
        return None

def extract_relations(artist_name, text):
    """
    Use LLM to extract inspired/collaborated artists.
    """
    if not settings.OPENAI_API_KEY:
        logging.error("OPENAI_API_KEY is not set.")
        return None

    prompt = f"""
    Analyze the following text about the artist "{artist_name}" and extract:
    1. Artists that inspired them.
    2. Artists they have collaborated with.
    
    Return the result strictly as a valid JSON object with keys "inspired_by" (list of strings) and "collaborated_with" (list of strings).
    Do not add markdown formatting or extra text.
    
    Text:
    {text}

    Output:
    The output will be a JSON and must have the following format:
    {{"inspired_by": ["Artist 1", "Artist 2"], "collaborated_with": ["Artist 3", "Artist 4"]}}
    """

    client = openai.OpenAI(api_key=settings.OPENAI_API_KEY, base_url="https://api.deepseek.com")
    response = client.chat.completions.create(
    model="deepseek-chat",
    messages=[
        {"role": "user", "content": prompt}
    ],
    temperature=0,
    stream=False
    )

    llm_response = response.choices[0].message.content.strip().replace("```json", "").replace("```","")
    return llm_response

if __name__ == "__main__":
    artist = "Drake (singer)"
    content = search_wikipedia(artist)
    if content:
        relations = extract_relations(artist, content)
        if relations:
            import ast
            print(ast.literal_eval(relations))
