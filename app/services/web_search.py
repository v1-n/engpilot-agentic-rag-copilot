import os
from dotenv import load_dotenv
from tavily import TavilyClient

load_dotenv()
tavily_api_key = os.getenv("TAVILY_API_KEY")

client = TavilyClient(api_key=tavily_api_key) if tavily_api_key else None


def search_web(query: str, max_results: int = 3) -> list[dict]:
    if not query or not query.strip():
        return []

    if not client:
        print("Please set TAVILY_API_KEY environment variable")
        return []

    results = []
    try:
        response = client.search(
            query=query,
            search_depth="basic",
            max_results=max_results,
            timeout=15.0,
        )

        for item in response.get("results", []):
            url = item.get("url")
            content = item.get("content")
            if not url or not content:
                continue

            results.append(
                {
                    "title": item.get("title", ""),
                    "url": url,
                    "content": content,
                    "score": item.get("score", 0.0),
                }
            )
        return results
    except Exception as e:
        print(f"Search error: {e}")
        return []


if __name__ == "__main__":

    results = search_web("Render cloud service status outage")
    for i, item in enumerate(results, start=1):
        print(
            f"- {i} : {item['title']}\n  {item['url']}\n  {item['content']}\n  {item['score']}\n"
        )