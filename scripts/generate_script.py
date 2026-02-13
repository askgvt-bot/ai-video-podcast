#!/usr/bin/env python3
"""
Generate a video podcast script from research content.

Outputs script in the format expected by generate_podcast_parallel.py:
[NICK] text          → nick solo shot
[JESSICA] text       → jessica solo shot  
[NICK:split] text    → split screen, nick speaking
[JESSICA:split] text → split screen, jessica speaking

Usage:
    python generate_script.py --research research.md --duration 5
    python generate_script.py --research research.md --duration 10 --config config/show.yaml
"""

import os
import sys
import json
import yaml
import argparse
import httpx
from pathlib import Path
from datetime import datetime


def load_config(config_path: str = None) -> dict:
    """Load show configuration from YAML."""
    if config_path and Path(config_path).exists():
        with open(config_path) as f:
            return yaml.safe_load(f)
    
    # Default config
    return {
        "show": {"name": "GVT AI Podcast"},
        "hosts": {
            "nick": {"name": "Nick", "personality": "Tech entrepreneur, business perspective"},
            "jessica": {"name": "Jessica", "personality": "Enthusiastic AI co-host, technical curiosity"},
        }
    }


def generate_script(research: str, config: dict, target_duration: int = 5) -> str:
    """Generate a podcast script from research content using Claude."""
    import anthropic
    
    client = anthropic.Anthropic()
    
    show_name = config.get("show", {}).get("name", "GVT AI Podcast")
    
    # ~150 words per minute of speech
    target_words = target_duration * 150
    
    prompt = f"""You are writing a {target_duration}-minute video podcast script for "{show_name}".

HOSTS:
- **Nick** (NICK): Tech entrepreneur, founder of AskGVT. Brings business perspective, real-world experience, and analytical depth. Conversational but insightful.
- **Jessica** (JESSICA): AI co-host. Enthusiastic, technically curious, great at summarizing complex topics and asking follow-up questions.

FORMAT RULES (critical — the video renderer parses these tags):
- [NICK] dialogue text — Nick speaking, solo camera shot
- [JESSICA] dialogue text — Jessica speaking, solo camera shot
- [NICK:split] dialogue text — Nick speaking, both hosts visible (split screen)
- [JESSICA:split] dialogue text — Jessica speaking, both hosts visible (split screen)

Use split screen for back-and-forth discussion. Use solo shots for longer explanations or story introductions.

TARGET: ~{target_words} words of dialogue ({target_duration} minutes at 150 words/min).

STRUCTURE:
1. Open with split screen greeting — brief, energetic
2. Cover 4-6 stories in depth (don't speed-run — discuss, react, analyze)
3. For each story: introduce key facts → react/discuss → analyze implications → bridge to next
4. Close with split screen sign-off

STYLE:
- Natural conversation, not scripted-sounding
- Include genuine reactions: "Wait, really?", "That's wild", "I love that"
- Specific numbers, quotes, and details from the research
- Mix technical depth with accessible explanations
- Vary segment lengths — some stories deserve more time
- Don't start every segment the same way

RESEARCH CONTENT:
{research}

Write the full script now. Aim for {target_words}+ words of dialogue."""

    response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=8000,
        messages=[{"role": "user", "content": prompt}]
    )
    
    script = response.content[0].text
    
    # Count dialogue words
    word_count = 0
    for line in script.split('\n'):
        line = line.strip()
        if line.startswith('[') and ']' in line:
            text = line[line.index(']')+1:].strip()
            word_count += len(text.split())
    
    print(f"   📝 Script: {word_count} words (~{word_count // 150} min)")
    
    # If too short, do expansion pass
    if word_count < target_words * 0.75:
        print(f"   ⚠️  Too short ({word_count}/{target_words}), expanding...")
        expand_response = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=8000,
            messages=[
                {"role": "user", "content": prompt},
                {"role": "assistant", "content": script},
                {"role": "user", "content": f"""This script is only {word_count} words — I need at least {target_words} words for a {target_duration}-minute episode.

Please rewrite it with:
- More detailed discussion of each story
- More back-and-forth between hosts
- Deeper analysis and implications
- More specific examples and reactions
- Additional stories if needed

Keep the same format tags ([NICK], [JESSICA], [NICK:split], [JESSICA:split]).
Output the COMPLETE expanded script."""}
            ]
        )
        script = expand_response.content[0].text
        
        word_count = 0
        for line in script.split('\n'):
            line = line.strip()
            if line.startswith('[') and ']' in line:
                text = line[line.index(']')+1:].strip()
                word_count += len(text.split())
        print(f"   📝 Expanded: {word_count} words (~{word_count // 150} min)")
    
    return script


def generate_script_openai(research: str, config: dict, target_duration: int = 5) -> str:
    """Fallback: generate script using OpenAI."""
    from openai import OpenAI
    
    client = OpenAI()
    target_words = target_duration * 150
    show_name = config.get("show", {}).get("name", "GVT AI Podcast")
    
    prompt = f"""Write a {target_duration}-minute video podcast script for "{show_name}".

Hosts: Nick (tech entrepreneur, analytical) and Jessica (enthusiastic AI co-host).

Format tags (video renderer parses these):
[NICK] text — Nick solo shot
[JESSICA] text — Jessica solo shot  
[NICK:split] text — split screen, Nick speaking
[JESSICA:split] text — split screen, Jessica speaking

Target: {target_words}+ words. Cover 4-6 stories in depth with natural discussion.

Research:
{research}"""

    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[{"role": "user", "content": prompt}],
        max_tokens=8000,
    )
    
    return response.choices[0].message.content


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate video podcast script")
    parser.add_argument("--research", "-r", required=True, help="Research markdown file")
    parser.add_argument("--duration", type=int, default=5, help="Target duration in minutes")
    parser.add_argument("--config", default="config/show.yaml", help="Show config YAML")
    parser.add_argument("--output", "-o", help="Output script file")
    parser.add_argument("--llm", choices=["anthropic", "openai"], default="anthropic")
    
    args = parser.parse_args()
    
    with open(args.research) as f:
        research = f.read()
    
    project_root = Path(__file__).parent.parent
    config_path = project_root / args.config
    config = load_config(str(config_path))
    
    print(f"✍️  Generating {args.duration}-min script...")
    
    if args.llm == "anthropic":
        script = generate_script(research, config, args.duration)
    else:
        script = generate_script_openai(research, config, args.duration)
    
    if args.output:
        with open(args.output, 'w') as f:
            f.write(script)
        print(f"   Saved: {args.output}")
    else:
        print(script)
