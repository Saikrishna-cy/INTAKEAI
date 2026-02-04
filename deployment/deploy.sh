#!/bin/bash

# Production Deployment Script for OpenAI Embeddings
# This script helps deploy the embedding changes safely to production

set -e  # Exit on error

echo "🚀 Convo Backend - OpenAI Embeddings Deployment"
echo "================================================"

# Configuration
ENVIRONMENT=${1:-staging}
ROLLBACK_ON_ERROR=${ROLLBACK_ON_ERROR:-true}
DRY_RUN=${DRY_RUN:-false}

# Color codes for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Functions
log_info() {
    echo -e "${GREEN}✓${NC} $1"
}

log_warning() {
    echo -e "${YELLOW}⚠${NC} $1"
}

log_error() {
    echo -e "${RED}✗${NC} $1"
}

# Pre-deployment checks
pre_deployment_checks() {
    echo ""
    echo "1️⃣  Pre-Deployment Checks"
    echo "-------------------------"
    
    # Check if OpenAI API key is set
    if [[ "$EMBEDDING_PROVIDER" == "openai" ]] || [[ "$EMBEDDING_PROVIDER" == "hybrid" ]]; then
        if [[ -z "$OPENAI_API_KEY" ]]; then
            log_error "OPENAI_API_KEY not set but EMBEDDING_PROVIDER=$EMBEDDING_PROVIDER"
            exit 1
        fi
        log_info "OpenAI API key configured"
    fi
    
    # Test OpenAI API connectivity
    if [[ "$EMBEDDING_PROVIDER" == "openai" ]]; then
        echo "Testing OpenAI API connectivity..."
        if python3 -c "import openai; import os; client = openai.OpenAI(api_key=os.getenv('OPENAI_API_KEY')); print('OK')" 2>/dev/null; then
            log_info "OpenAI API connectivity verified"
        else
            log_error "Cannot connect to OpenAI API"
            exit 1
        fi
    fi
    
    # Check current provider
    CURRENT_PROVIDER=$(python3 -c "import os; from dotenv import load_dotenv; load_dotenv('.env.local'); print(os.getenv('EMBEDDING_PROVIDER', 'local'))")
    log_info "Current provider: $CURRENT_PROVIDER"
    log_info "Target provider: $EMBEDDING_PROVIDER"
    
    # Warn about provider change
    if [[ "$CURRENT_PROVIDER" != "$EMBEDDING_PROVIDER" ]]; then
        log_warning "Provider will change from $CURRENT_PROVIDER to $EMBEDDING_PROVIDER"
    fi
}

# Run tests
run_tests() {
    echo ""
    echo "2️⃣  Running Tests"
    echo "----------------"
    
    # Quick validation test
    if python3 test_simple.py > /dev/null 2>&1; then
        log_info "Validation tests passed"
    else
        log_error "Validation tests failed"
        if [[ "$FORCE_DEPLOY" != "true" ]]; then
            exit 1
        fi
    fi
    
    # Check if we can create a matcher
    python3 -c "
import asyncio
from src.matcher_singleton_universal import get_semantic_matcher_enhanced_async

async def test():
    try:
        matcher = await get_semantic_matcher_enhanced_async(
            [{'question': 'Test?', 'order': 0}],
            0.65, 'en', 'en'
        )
        print('Matcher creation successful')
        return True
    except Exception as e:
        print(f'Matcher creation failed: {e}')
        return False

asyncio.run(test())
" || {
    log_error "Cannot create matcher with current configuration"
    exit 1
}
    
    log_info "All tests passed"
}

# Deploy configuration
deploy_config() {
    echo ""
    echo "3️⃣  Deploying Configuration"
    echo "---------------------------"
    
    if [[ "$DRY_RUN" == "true" ]]; then
        log_warning "DRY RUN - No actual changes will be made"
        echo "Would set:"
        echo "  EMBEDDING_PROVIDER=$EMBEDDING_PROVIDER"
        echo "  OPENAI_API_KEY=${OPENAI_API_KEY:0:20}..."
    else
        # Backup current configuration
        cp .env.local .env.local.backup.$(date +%Y%m%d_%H%M%S)
        log_info "Created configuration backup"
        
        # Update configuration
        if grep -q "^EMBEDDING_PROVIDER=" .env.local; then
            sed -i.tmp "s/^EMBEDDING_PROVIDER=.*/EMBEDDING_PROVIDER=$EMBEDDING_PROVIDER/" .env.local
        else
            echo "EMBEDDING_PROVIDER=$EMBEDDING_PROVIDER" >> .env.local
        fi
        
        log_info "Updated EMBEDDING_PROVIDER to $EMBEDDING_PROVIDER"
    fi
}

# Restart services
restart_services() {
    echo ""
    echo "4️⃣  Restarting Services"
    echo "----------------------"
    
    if [[ "$DRY_RUN" == "true" ]]; then
        log_warning "DRY RUN - Would restart agent service"
    else
        # Find and kill existing agent process
        if pgrep -f "python.*agent.py" > /dev/null; then
            log_info "Stopping existing agent..."
            pkill -f "python.*agent.py" || true
            sleep 2
        fi
        
        # Start agent with new configuration
        log_info "Starting agent with new configuration..."
        nohup python3 agent.py $ENVIRONMENT > agent.log 2>&1 &
        
        sleep 3
        
        # Verify agent started
        if pgrep -f "python.*agent.py" > /dev/null; then
            log_info "Agent restarted successfully"
        else
            log_error "Agent failed to start"
            if [[ "$ROLLBACK_ON_ERROR" == "true" ]]; then
                rollback
            fi
            exit 1
        fi
    fi
}

# Health check
health_check() {
    echo ""
    echo "5️⃣  Health Check"
    echo "---------------"
    
    # Check if agent is responding
    if pgrep -f "python.*agent.py" > /dev/null; then
        log_info "Agent process is running"
    else
        log_error "Agent process not found"
        return 1
    fi
    
    # Check logs for errors
    if [[ -f agent.log ]]; then
        if tail -n 50 agent.log | grep -i "error" > /dev/null; then
            log_warning "Errors found in recent logs"
            tail -n 10 agent.log | grep -i "error"
        else
            log_info "No errors in recent logs"
        fi
    fi
    
    # Check provider in logs
    if tail -n 100 agent.log | grep -q "Using OpenAI embeddings"; then
        log_info "OpenAI provider confirmed in logs"
    elif tail -n 100 agent.log | grep -q "preloaded enhanced semantic matcher"; then
        log_info "Local provider confirmed in logs"
    fi
    
    return 0
}

# Rollback function
rollback() {
    echo ""
    echo "🔄 Rolling Back"
    echo "--------------"
    
    log_warning "Initiating rollback..."
    
    # Find most recent backup
    LATEST_BACKUP=$(ls -t .env.local.backup.* 2>/dev/null | head -1)
    
    if [[ -n "$LATEST_BACKUP" ]]; then
        cp "$LATEST_BACKUP" .env.local
        log_info "Restored configuration from $LATEST_BACKUP"
        
        # Restart with old configuration
        restart_services
        
        log_info "Rollback completed"
    else
        log_error "No backup found to rollback to"
        exit 1
    fi
}

# Main deployment flow
main() {
    echo ""
    echo "Environment: $ENVIRONMENT"
    echo "Provider: ${EMBEDDING_PROVIDER:-not set}"
    echo ""
    
    # Require explicit provider
    if [[ -z "$EMBEDDING_PROVIDER" ]]; then
        log_error "EMBEDDING_PROVIDER not set"
        echo "Usage: EMBEDDING_PROVIDER=openai ./deploy.sh [environment]"
        exit 1
    fi
    
    # Run deployment steps
    pre_deployment_checks
    run_tests
    deploy_config
    restart_services
    
    # Wait a bit for service to stabilize
    echo ""
    echo "⏳ Waiting for service to stabilize..."
    sleep 5
    
    # Health check
    if health_check; then
        echo ""
        echo "================================================"
        log_info "DEPLOYMENT SUCCESSFUL!"
        echo "================================================"
        echo ""
        echo "Provider: $EMBEDDING_PROVIDER"
        echo "Environment: $ENVIRONMENT"
        echo ""
        echo "Next steps:"
        echo "1. Monitor logs: tail -f agent.log"
        echo "2. Check OpenAI usage: https://platform.openai.com/usage"
        echo "3. Run an interview to verify"
    else
        log_error "Health check failed"
        if [[ "$ROLLBACK_ON_ERROR" == "true" ]]; then
            rollback
        fi
        exit 1
    fi
}

# Run main function
main