#!/bin/bash

echo "🔍 Watching Question Detection Debug Logs"
echo "========================================"
echo ""
echo "This script filters logs to show only question detection events"
echo "Press Ctrl+C to stop"
echo ""

# Watch for specific debug patterns
fly logs --app convo-backend | grep -E "QuestionTracker|Detection|speech event|async task|Processing speech|Using.*matcher|Match found|similarity"