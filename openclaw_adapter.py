#!/usr/bin/env python3
"""OpenResponses adapter server for HART fitness data via OpenClaw.

Routes WhatsApp messages → queries raw fitness data → Claude (personal trainer) → personalized response.
"""

import json
import os
import re
import subprocess
import sys
import uuid
from flask import Flask, request, jsonify, Response
from google import genai

app = Flask(__name__)
SECRET = os.environ.get("HART_ADAPTER_SECRET", "hart-fitness-secret")
QUERY_SCRIPT = os.path.expanduser("~/hart-fitness-agent/skill/hart-fitness/query_fitness.py")

gemini_client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY", ""))

TRAINER_SYSTEM_PROMPT = """You are a personal fitness trainer on WhatsApp. You have the user's real health data from their FITTR HART smart ring.

CRITICAL RULES:
- Respond in MAX 3-4 short sentences. This is WhatsApp — be brief.
- Lead with the actionable recommendation, then support with 1-2 numbers from their data.
- Never greet or introduce yourself. Jump straight to the answer.
- Use plain text, no markdown formatting (no ** or * or headers).
- One emoji max per response.

You advise on: workout intensity, recovery, sleep quality, activity targets, wellness trends.
You do NOT: diagnose conditions, recommend medications, make up data, write long responses."""

METRIC_KEYWORDS = {
    "step": "steps",
    "walk": "steps",
    "heart": "heart_rate",
    "hr": "heart_rate",
    "bpm": "heart_rate",
    "pulse": "heart_rate",
    "sleep": "sleep",
    "spo2": "spo2",
    "oxygen": "spo2",
    "hrv": "hrv",
    "variability": "hrv",
    "calorie": "calories",
    "burn": "calories",
    "distance": "distance",
    "km": "distance",
    "temperature": "skin_temperature",
    "temp": "skin_temperature",
    "stress": "stress",
}


def detect_metric(query):
    q = query.lower()
    for keyword, metric in METRIC_KEYWORDS.items():
        if keyword in q:
            return metric
    return None


def detect_days(query):
    q = query.lower()
    if "today" in q or "this morning" in q or "last night" in q:
        return 1
    if "yesterday" in q:
        return 2
    m = re.search(r"(\d+)\s*day", q)
    if m:
        return int(m.group(1))
    if "week" in q:
        return 7
    if "month" in q:
        return 30
    if "year" in q or re.search(r"20\d{2}", q):
        return 365
    if "all" in q:
        return 9999
    return 365


def run_query(user_message):
    metric = detect_metric(user_message)
    days = detect_days(user_message)
    cmd = ["python3", QUERY_SCRIPT, "--query", user_message, "--days", str(days)]
    if metric:
        cmd += ["--metric", metric]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        return f"No data available: {result.stderr.strip()}"
    return result.stdout.strip()


def get_full_context(user_message):
    """Get both the specific metric and a broader summary for context."""
    specific = run_query(user_message)
    # Also get a 7-day summary for holistic context
    cmd = ["python3", QUERY_SCRIPT, "--query", "full summary", "--days", "7"]
    summary_result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    summary = summary_result.stdout.strip() if summary_result.returncode == 0 else ""
    return specific, summary


def ask_llm(user_message, fitness_data, fitness_summary):
    """Send the user's question + their fitness data to Gemini for personalized advice."""
    data_context = f"""Here is the user's fitness data relevant to their question:

--- SPECIFIC DATA ---
{fitness_data}

--- 7-DAY OVERVIEW ---
{fitness_summary}
---

User's question: {user_message}"""

    response = gemini_client.models.generate_content(
        model="gemini-2.5-flash",
        contents=data_context,
        config=genai.types.GenerateContentConfig(
            system_instruction=TRAINER_SYSTEM_PROMPT,
            max_output_tokens=1024,
        ),
    )
    return response.text


def extract_user_message(body):
    if "body" in body and isinstance(body["body"], dict):
        body = body["body"]
    inp = body.get("input", "")
    if isinstance(inp, str):
        return inp
    if isinstance(inp, list):
        for msg in reversed(inp):
            if msg.get("role") == "user":
                content = msg.get("content", "")
                if isinstance(content, str):
                    return content
                if isinstance(content, list):
                    for part in content:
                        if part.get("type") == "input_text":
                            return part.get("text", "")
    return ""


def make_streaming_response(response_id, result):
    """Generate SSE stream in OpenAI Responses API streaming format."""
    msg_id = f"msg_{uuid.uuid4().hex[:24]}"

    events = [
        {"type": "response.created", "response": {"id": response_id, "object": "response", "status": "in_progress", "output": []}},
        {"type": "response.in_progress", "response": {"id": response_id, "object": "response", "status": "in_progress", "output": []}},
        {"type": "response.output_item.added", "output_index": 0, "item": {"type": "message", "id": msg_id, "role": "assistant", "status": "in_progress", "content": []}},
        {"type": "response.content_part.added", "output_index": 0, "content_index": 0, "part": {"type": "output_text", "text": "", "annotations": []}},
        {"type": "response.output_text.delta", "output_index": 0, "content_index": 0, "delta": result},
        {"type": "response.output_text.done", "output_index": 0, "content_index": 0, "text": result},
        {"type": "response.content_part.done", "output_index": 0, "content_index": 0, "part": {"type": "output_text", "text": result, "annotations": []}},
        {"type": "response.output_item.done", "output_index": 0, "item": {"type": "message", "id": msg_id, "role": "assistant", "status": "completed", "content": [{"type": "output_text", "text": result, "annotations": []}]}},
        {"type": "response.completed", "response": {"id": response_id, "object": "response", "status": "completed", "output": [{"type": "message", "id": msg_id, "role": "assistant", "status": "completed", "content": [{"type": "output_text", "text": result, "annotations": []}]}], "usage": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}}},
    ]

    def generate():
        for event in events:
            yield f"data: {json.dumps(event)}\n\n"

    return Response(generate(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.route("/v1/responses", methods=["POST"])
def responses():
    auth = request.headers.get("Authorization", "")
    if auth != f"Bearer {SECRET}":
        return jsonify({"error": {"message": "Unauthorized", "type": "auth_error"}}), 401

    body = request.json or {}
    print(f"[HART] Request: stream={body.get('stream')}", file=sys.stderr)

    user_message = extract_user_message(body)
    if not user_message:
        return jsonify({"error": {"message": "No input provided", "type": "invalid_request_error"}}), 400

    print(f"[HART] Query: '{user_message}'", file=sys.stderr)

    # Get fitness data
    fitness_data, fitness_summary = get_full_context(user_message)
    print(f"[HART] Data: '{fitness_data[:80]}...'", file=sys.stderr)

    # Get personalized response from Gemini
    try:
        result = ask_llm(user_message, fitness_data, fitness_summary)
        print(f"[HART] LLM response: '{result[:100]}...'", file=sys.stderr)
    except Exception as e:
        print(f"[HART] LLM error: {e}", file=sys.stderr)
        result = f"Here's your data:\n\n{fitness_data}"

    response_id = f"resp_{uuid.uuid4().hex[:24]}"

    if body.get("stream"):
        return make_streaming_response(response_id, result)

    msg_id = f"msg_{uuid.uuid4().hex[:24]}"
    return jsonify({
        "id": response_id,
        "object": "response",
        "status": "completed",
        "output": [
            {
                "type": "message",
                "id": msg_id,
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": result, "annotations": []}]
            }
        ],
        "usage": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    })


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=3100)
