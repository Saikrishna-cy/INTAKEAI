#!/bin/bash

# Emergency Fix Deployment Script for Question Tracking
# This deploys the critical agent.py fix to production

set -e  # Exit on error

echo "🚨 Emergency Fix Deployment: Question Tracking"
echo "=============================================="
echo ""

# Color codes for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

log_info() {
    echo -e "${GREEN}✓${NC} $1"
}

log_warning() {
    echo -e "${YELLOW}⚠${NC} $1"
}

log_error() {
    echo -e "${RED}✗${NC} $1"
}

# Check if we're in the right directory
if [[ ! -f "agent.py" ]]; then
    log_error "agent.py not found. Please run from /Users/rennychan/HikaruV2/convo-backend"
    exit 1
fi

echo "1️⃣  Pre-Deployment Checks"
echo "-------------------------"

# Verify the fix is in place
if grep -q "find_question_in_speech_async" agent.py; then
    log_info "Fix verified in agent.py"
else
    log_error "Fix not found in agent.py - method call still broken"
    exit 1
fi

# Quick syntax check
if python3 -m py_compile agent.py 2>/dev/null; then
    log_info "Python syntax check passed"
else
    log_error "Python syntax error in agent.py"
    exit 1
fi

echo ""
echo "2️⃣  Deploying to Fly.io"
echo "----------------------"

# Deploy to Fly.io
log_info "Deploying to production..."

# Using flyctl deploy command
if command -v flyctl &> /dev/null; then
    flyctl deploy --app convo-backend --force-machines
    DEPLOY_STATUS=$?
elif command -v fly &> /dev/null; then
    fly deploy --app convo-backend --force-machines
    DEPLOY_STATUS=$?
else
    log_error "Fly CLI not found. Please install: https://fly.io/docs/hands-on/install-flyctl/"
    exit 1
fi

if [[ $DEPLOY_STATUS -eq 0 ]]; then
    log_info "Deployment successful!"
else
    log_error "Deployment failed with status $DEPLOY_STATUS"
    exit 1
fi

echo ""
echo "3️⃣  Post-Deployment Verification"
echo "-------------------------------"

# Wait for deployment to stabilize
echo "Waiting 30 seconds for deployment to stabilize..."
sleep 30

# Check if the app is healthy
log_info "Checking app health..."
fly status --app convo-backend

echo ""
echo "================================================"
log_info "DEPLOYMENT COMPLETE!"
echo "================================================"
echo ""
echo "Next steps:"
echo "1. Monitor logs: fly logs --app convo-backend"
echo "2. Run the monitoring script: python3 deployment/monitor_questions.py"
echo "3. Check OpenAI usage: https://platform.openai.com/usage"
echo ""
echo "To rollback if needed:"
echo "  fly deploy --app convo-backend --image <previous-image>"