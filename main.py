import os
import json
import requests
from groq import Groq
from dotenv import load_dotenv

load_dotenv()

client = Groq(api_key=os.getenv("GROQ_KEY"))


# -----------------------------
# Fact Check DB
# -----------------------------
def search_factcheck(claim):

    url = "https://factchecktools.googleapis.com/v1alpha1/claims:search"

    params = {
        "query": claim,
        "key": os.getenv("GOOGLE_KEY")
    }

    try:
        r = requests.get(url, params=params, timeout=10)
        data = r.json()
    except Exception:
        return []

    results = []

    if "claims" in data:
        for item in data["claims"][:3]:
            results.append({
                "title": item.get("text", ""),
                "link": item.get("claimReview", [{}])[0].get("url", ""),
                "source": "Google Fact Check"
            })

    return results


# -----------------------------
# Web Search
# -----------------------------
def web_search(claim):

    url = "https://google.serper.dev/search"

    headers = {
        "X-API-KEY": os.getenv("SERPER_KEY")
    }

    payload = {
        "q": f"fact check {claim}"
    }

    try:
        r = requests.post(url, headers=headers, json=payload, timeout=10)
        results = r.json().get("organic", [])[:5]
    except Exception:
        return []

    return [
        {
            "title": i.get("title", ""),
            "link": i.get("link", ""),
            "source": "Web"
        }
        for i in results
    ]


# -----------------------------
# YouTube ID
# -----------------------------
def extract_youtube_id(url):

    if "youtu.be/" in url:
        return url.split("youtu.be/")[1].split("?")[0]

    if "watch?v=" in url:
        return url.split("v=")[1].split("&")[0]

    if "shorts/" in url:
        return url.split("shorts/")[1].split("?")[0]

    return None


# -----------------------------
# Transcript (with fallback)
# -----------------------------
def extract_youtube_transcript(url):

    from youtube_transcript_api import YouTubeTranscriptApi

    video_id = extract_youtube_id(url)

    if not video_id:
        return {
            "success": False,
            "error": "Could not extract video ID from URL"
        }

    transcript_entries = None

    # ------ Fallback chain ------

    # 1) Try manual English transcript
    try:
        transcript_list = YouTubeTranscriptApi.list_transcripts(video_id)
        manual = transcript_list.find_manually_created_transcript(["en"])
        transcript_entries = manual.fetch()
    except Exception:
        pass

    # 2) Try auto-generated English transcript
    if transcript_entries is None:
        try:
            transcript_list = YouTubeTranscriptApi.list_transcripts(video_id)
            generated = transcript_list.find_generated_transcript(["en"])
            transcript_entries = generated.fetch()
        except Exception:
            pass

    # 3) Try any available language transcript
    if transcript_entries is None:
        try:
            transcript_list = YouTubeTranscriptApi.list_transcripts(video_id)
            for t in transcript_list:
                transcript_entries = t.fetch()
                break
        except Exception:
            pass

    # 4) Last resort: plain get_transcript (handles edge cases)
    if transcript_entries is None:
        try:
            transcript_entries = YouTubeTranscriptApi.get_transcript(video_id)
        except Exception:
            pass

    if transcript_entries is None:
        return {
            "success": False,
            "error": "No transcript available for this video (tried manual, auto-generated, and all languages)"
        }

    # Normalise keys — different API paths return different key names
    formatted = []
    for t in transcript_entries:
        text = t.get("text", "") if isinstance(t, dict) else getattr(t, "text", str(t))
        start = t.get("start", 0) if isinstance(t, dict) else getattr(t, "start", 0)
        formatted.append({
            "text": text,
            "timestamp": start
        })

    transcript_text = " ".join([f["text"] for f in formatted])

    return {
        "success": True,
        "transcript": transcript_text[:6000],
        "segments": formatted
    }


# -----------------------------
# Extract Claims
# -----------------------------
def extract_claims(transcript):

    try:
        response = client.chat.completions.create(

            model="llama-3.3-70b-versatile",

            response_format={"type": "json_object"},

            messages=[{
                "role": "user",
                "content": f"""You are a fact-checking assistant.

Read the following transcript carefully and extract between 2 and 6 **verifiable factual claims**.

Rules:
- Each claim must be a concrete, fact-checkable statement (not an opinion).
- Include an approximate timestamp (in seconds) from the transcript for each claim.
- Return ONLY valid JSON.

Return JSON in this exact format:

{{
  "claims": [
    {{"claim": "...", "timestamp": "approximate time in seconds"}}
  ]
}}

Transcript:
{transcript}
"""
            }]
        )

        data = json.loads(response.choices[0].message.content)
        claims = data.get("claims", [])

        # Ensure we have a list of dicts with required keys
        valid_claims = []
        for c in claims:
            if isinstance(c, dict) and "claim" in c:
                valid_claims.append({
                    "claim": c["claim"],
                    "timestamp": c.get("timestamp", "")
                })

        return valid_claims if valid_claims else []

    except Exception:
        return []


# -----------------------------
# LLM Verification
# -----------------------------
def llm_verify(claim, sources):

    context = "\n".join(
        [f"- {s.get('title', '')} — {s.get('link', '')}" for s in sources]
    )

    try:
        response = client.chat.completions.create(

            model="llama-3.3-70b-versatile",

            response_format={"type": "json_object"},

            messages=[{
                "role": "user",
                "content": f"""You are a professional fact checker.

Evaluate the following claim using the sources provided.

Claim:
{claim}

Sources:
{context}

Return JSON in this exact format:

{{
  "verdict": "true" or "false" or "misleading" or "unverified",
  "confidence": <number between 0 and 1>,
  "reasoning": "short explanation of your verdict",
  "sources_used": ["url1", "url2"]
}}
"""
            }]
        )

        result = json.loads(response.choices[0].message.content)

        # Normalise & validate
        verdict = str(result.get("verdict", "unverified")).strip().lower()
        if verdict not in ("true", "false", "misleading", "unverified"):
            verdict = "unverified"

        confidence = result.get("confidence", 0)
        try:
            confidence = float(confidence)
            confidence = max(0.0, min(1.0, confidence))
        except (ValueError, TypeError):
            confidence = 0.0

        return {
            "verdict": verdict,
            "confidence": confidence,
            "reasoning": str(result.get("reasoning", "No reasoning provided")),
            "sources_used": result.get("sources_used", [])
        }

    except Exception:
        return {
            "verdict": "unverified",
            "confidence": 0,
            "reasoning": "LLM verification failed",
            "sources_used": []
        }


# -----------------------------
# Verify Claim
# -----------------------------
def verify_claim(claim):

    fc = search_factcheck(claim)

    web = web_search(claim)

    sources = fc + web

    if not sources:

        return {
            "verdict": "unverified",
            "confidence": 0,
            "reasoning": "No sources found",
            "sources_used": []
        }

    return llm_verify(claim, sources)


# -----------------------------
# Majority Verdict
# -----------------------------
def aggregate_verdicts(claim_results):

    score = {
        "true": 0,
        "false": 0,
        "misleading": 0,
        "unverified": 0
    }

    for c in claim_results:
        verdict = str(c.get("verdict", "unverified")).strip().lower()
        if verdict in score:
            score[verdict] += 1
        else:
            score["unverified"] += 1

    return max(score, key=score.get)


# -----------------------------
# MAIN PIPELINE
# -----------------------------
def factcheck(input_text):

    is_youtube = (
        input_text.startswith("http")
        and ("youtube.com" in input_text or "youtu.be" in input_text)
    )

    is_url = input_text.startswith("http") and not is_youtube

    if is_youtube:
        # existing YouTube code stays exactly as is
        ...

    elif is_url:
        from newspaper import Article
        try:
            article = Article(input_text)
            article.download()
            article.parse()
            claim_text = f"{article.title}\n\n{article.text[:2000]}"
        except Exception as e:
            return {"error": f"Could not extract article: {str(e)}"}
        result = verify_claim(claim_text)
        return {"type": "text", "result": result}

    else:
        result = verify_claim(input_text)
        return {"type": "text", "result": result}