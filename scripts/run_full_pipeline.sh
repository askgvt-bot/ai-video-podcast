#!/bin/bash
# Full video podcast pipeline: news → script → video → stop pod
# Usage: ./run_full_pipeline.sh [--pod-id POD_ID] [--duration MINS]

set -e
cd "$(dirname "$0")/.."

POD_ID="${POD_ID:-sh7mks7lgtbj9n}"
DURATION="${DURATION:-5}"
DATE=$(date +%Y-%m-%d)

# Parse CLI args
while [[ $# -gt 0 ]]; do
    case $1 in
        --pod-id) POD_ID="$2"; shift 2;;
        --duration) DURATION="$2"; shift 2;;
        *) echo "Unknown arg: $1"; exit 1;;
    esac
done

echo "🎬 Full Pipeline - $DATE"
echo "   Pod: $POD_ID | Duration: ${DURATION}min"

# 1. Ensure news API is running
if ! curl -s http://localhost:8400/ > /dev/null 2>&1; then
    echo "Starting news research API..."
    cd ~/Projects/ai-news-research
    nohup python3 main.py serve > /tmp/news-api.log 2>&1 &
    sleep 5
    cd -
fi

# 2. Create episode directory and fetch research
mkdir -p "episodes/$DATE"
echo "📰 Fetching latest news..."
curl -s "http://localhost:8400/podcast?hours=24&limit=8" | python3 -c "
import json, sys
data = json.load(sys.stdin)
stories = data.get('stories', [])
print(f'# AI News Research - $(date +\"%B %d, %Y\")')
print(f'# {len(stories)} top stories\n')
for i, s in enumerate(stories, 1):
    print(f'## Story {i}: {s[\"title\"]}')
    print(f'Source: {s[\"source\"]}')
    print(f'URL: {s[\"url\"]}')
    if s.get('summary'):
        print(f'Summary: {s[\"summary\"]}')
    print()
" > "episodes/$DATE/research.md"
echo "   Saved research to episodes/$DATE/research.md"

# 3. Run full pipeline with auto pod management
.venv/bin/python3 scripts/generate_episode.py \
    --research "episodes/$DATE/research.md" \
    --pod-id "$POD_ID" \
    --duration "$DURATION" \
    --output "$DATE"

echo "✅ Episode complete: episodes/$DATE/"
