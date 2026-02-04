#!/bin/bash

echo "🚀 Emergency Deploy: Fixing lang_code scope issue in question tracking"
echo "================================================"
echo ""

# Color codes for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo -e "${YELLOW}This fix addresses:${NC}"
echo "  - NameError: 'lang_code' not defined in question detection"
echo "  - Questions not being tracked in production"
echo "  - Silent failure in _process_agent_speech()"
echo ""

echo -e "${GREEN}Fixed by:${NC}"
echo "  - Changed 'lang_code' to 'participant_lang' (the correct variable)"
echo "  - Lines 388 and 391 in agent.py"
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
echo "Next steps:"
echo "1. Monitor logs: fly logs --app convo-backend | grep QuestionTracker"
echo "2. Watch debug output: ./watch_debug.sh"
echo "3. Test with a French interview to verify question tracking works"