#!/usr/bin/env python3
"""
Story Dedup Filter for AI Video Podcast

Two-layer dedup:
1. Filter obvious duplicates from research results using keyword overlap
2. Generate a "recent topics summary" to feed into the LLM script generator
   so it can exercise editorial judgment on borderline stories

Usage:
  # Check if a story is likely a duplicate
  python3 dedup_filter.py check "OpenAI releases GPT-5.4"

  # Get recent topics summary for LLM prompt injection
  python3 dedup_filter.py summary

  # Add topics from a new episode
  python3 dedup_filter.py add 2026-02-11 "Topic 1" "Topic 2" "Topic 3"

  # Prune entries older than lookback_days
  python3 dedup_filter.py prune
"""

import json
import sys
import os
from datetime import datetime, timedelta
from pathlib import Path

TOPICS_FILE = Path(__file__).parent / "recent_topics.json"

def load_topics():
    if TOPICS_FILE.exists():
        return json.loads(TOPICS_FILE.read_text())
    return {"episodes": [], "lookback_days": 7}

def save_topics(data):
    TOPICS_FILE.write_text(json.dumps(data, indent=2) + "\n")

def get_active_topics(data):
    """Return all topics within the lookback window."""
    cutoff = datetime.now() - timedelta(days=data.get("lookback_days", 7))
    topics = []
    for ep in data["episodes"]:
        ep_date = datetime.strptime(ep["date"], "%Y-%m-%d")
        if ep_date >= cutoff:
            topics.extend(ep["topics"])
    return topics

def tokenize(text):
    """Simple word tokenization, lowercase, strip common words."""
    stop = {"the", "a", "an", "is", "are", "was", "were", "in", "on", "at",
            "to", "for", "of", "and", "or", "but", "with", "from", "by", "its",
            "it", "that", "this", "has", "have", "had", "be", "been", "will",
            "about", "new", "vs", "says", "could", "would", "should"}
    words = set()
    for w in text.lower().split():
        w = w.strip(".,!?:;\"'()-[]{}$%")
        if w and w not in stop and len(w) > 2:
            words.add(w)
    return words

def check_duplicate(story_headline, threshold=0.35):
    """Check if a story headline overlaps with recent topics.
    Returns (is_duplicate: bool, overlap_score: float, matching_topic: str)
    """
    data = load_topics()
    active = get_active_topics(data)
    story_tokens = tokenize(story_headline)

    if not story_tokens:
        return False, 0.0, ""

    best_score = 0.0
    best_match = ""
    for topic in active:
        topic_tokens = tokenize(topic)
        if not topic_tokens:
            continue
        overlap = len(story_tokens & topic_tokens)
        # Jaccard-ish: overlap relative to the smaller set
        score = overlap / min(len(story_tokens), len(topic_tokens))
        if score > best_score:
            best_score = score
            best_match = topic

    return best_score >= threshold, best_score, best_match

def get_summary():
    """Generate a text summary of recent topics for LLM prompt injection."""
    data = load_topics()
    active_eps = []
    cutoff = datetime.now() - timedelta(days=data.get("lookback_days", 7))

    for ep in sorted(data["episodes"], key=lambda e: e["date"], reverse=True):
        ep_date = datetime.strptime(ep["date"], "%Y-%m-%d")
        if ep_date >= cutoff:
            active_eps.append(ep)

    if not active_eps:
        return "No recent episodes in the last 7 days."

    lines = ["RECENT EPISODES (avoid repeating these stories):"]
    for ep in active_eps:
        lines.append(f"\n{ep['date']}:")
        for t in ep["topics"]:
            lines.append(f"  - {t}")
    return "\n".join(lines)

def add_episode(date_str, topics):
    data = load_topics()
    # Remove existing entry for same date (update)
    data["episodes"] = [e for e in data["episodes"] if e["date"] != date_str]
    data["episodes"].append({"date": date_str, "topics": topics})
    save_topics(data)
    print(f"Added {len(topics)} topics for {date_str}")

def prune():
    data = load_topics()
    cutoff = datetime.now() - timedelta(days=data.get("lookback_days", 7))
    before = len(data["episodes"])
    data["episodes"] = [
        e for e in data["episodes"]
        if datetime.strptime(e["date"], "%Y-%m-%d") >= cutoff
    ]
    after = len(data["episodes"])
    save_topics(data)
    print(f"Pruned {before - after} old episodes, {after} remaining")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: dedup_filter.py {check|summary|add|prune} [args]")
        sys.exit(1)

    cmd = sys.argv[1]
    if cmd == "check":
        headline = " ".join(sys.argv[2:])
        is_dup, score, match = check_duplicate(headline)
        status = "DUPLICATE" if is_dup else "NEW"
        print(f"[{status}] score={score:.2f} headline='{headline}'")
        if match:
            print(f"  Best match: '{match}'")
    elif cmd == "summary":
        print(get_summary())
    elif cmd == "add":
        date_str = sys.argv[2]
        topics = sys.argv[3:]
        add_episode(date_str, topics)
    elif cmd == "prune":
        prune()
    else:
        print(f"Unknown command: {cmd}")
        sys.exit(1)
