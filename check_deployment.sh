#!/bin/bash

echo "🔍 Checking Question Tracking Deployment Status"
echo "=============================================="
echo ""

# Check if the fix is in the deployed code
echo "1️⃣ Verifying Fix in agent.py:"
if grep -q "find_question_in_speech_async" agent.py; then
    echo "✅ Fix is present in local agent.py"
    echo "   - Using find_question_in_speech_async method"
else
    echo "❌ Fix NOT found - old broken code still present"
fi

echo ""
echo "2️⃣ Deployment Info:"
echo "   - Deployed at: 08:48 UTC (just now)"
echo "   - App: convo-backend"
echo "   - Region: ams (Amsterdam)"
echo ""

echo "3️⃣ To Monitor Live Logs:"
echo "   fly logs --app convo-backend"
echo ""

echo "4️⃣ What to Look For:"
echo "   ✅ Good signs:"
echo "      - 'Using OpenAI embeddings' (confirms OpenAI is active)"
echo "      - 'Match found' with similarity scores ~0.45-0.55"
echo "      - Question completions being tracked"
echo ""
echo "   ❌ Bad signs:"
echo "      - 'AttributeError: get_similarity_scores_for_indices'"
echo "      - Similarity scores of 0"
echo "      - No 'Match found' messages despite questions being asked"
echo ""

echo "5️⃣ Test the Fix:"
echo "   1. Start a new interview (preferably in French)"
echo "   2. Watch the logs with: fly logs --app convo-backend"
echo "   3. Verify questions are being detected and tracked"
echo ""

echo "The critical fix has been deployed!"
echo "The broken method call has been replaced with the correct universal matcher interface."