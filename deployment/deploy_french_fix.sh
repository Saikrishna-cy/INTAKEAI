#!/bin/bash

echo "🚀 Emergency Deploy: Fixing French Question Detection"
echo "================================================"
echo ""

# Color codes for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo -e "${YELLOW}This fix addresses:${NC}"
echo "  - French questions scoring 0.43-0.50 (below threshold)"
echo "  - Only Q2 being detected in French interviews"
echo "  - OpenAI embeddings not using language-specific thresholds"
echo ""

echo -e "${GREEN}Solution:${NC}"
echo "  - Added language-specific thresholds for OpenAI"
echo "  - English: 0.50 (unchanged)"
echo "  - French/Non-English: 0.46 (lowered from 0.50)"
echo ""

# First, set the environment variable
echo -e "${YELLOW}Setting environment variable on Fly.io...${NC}"
fly secrets set OPENAI_SIMILARITY_THRESHOLD_NON_EN=0.46 --app convo-backend

echo ""
echo -e "${YELLOW}Starting deployment...${NC}"
echo ""

# Deploy to Fly.io
cd /Users/rennychan/HikaruV2/convo-backend
echo "📦 Deploying to Fly.io..."
fly deploy --ha=false

echo ""
echo -e "${GREEN}✅ Deployment complete!${NC}"
echo ""
echo "Expected results for French interviews:"
echo "  - Questions with scores 0.46-0.50 will now be detected"
echo "  - Based on logs, this should catch most French questions"
echo ""
echo "To monitor:"
echo "  fly logs --app convo-backend | grep -E 'QuestionTracker|similarity=|Match found'"