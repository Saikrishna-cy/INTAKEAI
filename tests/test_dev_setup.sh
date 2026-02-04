#!/bin/bash

# Dev environment setup and testing script for translation & embedding services
# This script helps you test the complete flow in your local development environment

set -e  # Exit on error

echo "=========================================="
echo "🚀 TRANSLATION & EMBEDDING DEV TEST SETUP"
echo "=========================================="

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Function to print colored messages
print_info() {
    echo -e "${BLUE}ℹ️  $1${NC}"
}

print_success() {
    echo -e "${GREEN}✅ $1${NC}"
}

print_error() {
    echo -e "${RED}❌ $1${NC}"
}

print_warning() {
    echo -e "${YELLOW}⚠️  $1${NC}"
}

# Check if we're in the correct directory
if [ ! -f "api_translation.py" ]; then
    print_error "Please run this script from the convo-backend directory"
    exit 1
fi

# Step 1: Check environment file
echo ""
print_info "Step 1: Checking environment configuration..."
if [ ! -f ".env.local" ]; then
    print_error ".env.local file not found!"
    print_info "Please create .env.local with your Supabase credentials"
    exit 1
else
    print_success ".env.local found"
fi

# Step 2: Activate virtual environment
echo ""
print_info "Step 2: Checking Python virtual environment..."

# Check if already in a virtual environment
if [[ "$VIRTUAL_ENV" != "" ]]; then
    print_success "Already in virtual environment: $(basename $VIRTUAL_ENV)"
elif [ -d "venv" ]; then
    print_success "Found venv directory"
    print_info "Activating venv..."
    source venv/bin/activate
elif [ -d "venv_linux" ]; then
    print_success "Found venv_linux directory"
    print_info "Activating venv_linux..."
    source venv_linux/bin/activate
else
    print_error "No virtual environment found!"
    print_info "Create one with: python3 -m venv venv"
    exit 1
fi

# Step 3: Check required packages
echo ""
print_info "Step 3: Checking required Python packages..."
python -c "import fastapi, supabase, openai" 2>/dev/null
if [ $? -eq 0 ]; then
    print_success "Required packages installed"
else
    print_warning "Some packages might be missing"
    print_info "Installing requirements..."
    pip install -r requirements.txt
fi

# Step 4: Start API server in background
echo ""
print_info "Step 4: Starting translation API server..."

# Check if API server is already running
if lsof -Pi :8001 -sTCP:LISTEN -t >/dev/null ; then
    print_warning "API server already running on port 8001"
    read -p "Kill existing server and restart? (y/n) " -n 1 -r
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        kill $(lsof -Pi :8001 -sTCP:LISTEN -t)
        sleep 2
    else
        print_info "Using existing server"
    fi
fi

# Start the API server if not running
if ! lsof -Pi :8001 -sTCP:LISTEN -t >/dev/null ; then
    print_info "Starting API server on port 8001..."
    python api_translation.py > api_server.log 2>&1 &
    API_PID=$!
    print_success "API server started (PID: $API_PID)"

    # Wait for server to be ready
    print_info "Waiting for server to be ready..."
    for i in {1..10}; do
        if curl -s http://localhost:8001/health > /dev/null 2>&1; then
            print_success "API server is ready!"
            break
        fi
        sleep 1
    done
fi

# Step 5: Run tests
echo ""
print_info "Step 5: Running test suite..."
echo ""

# Check if study ID was provided
if [ -n "$1" ]; then
    STUDY_ID=$1
    print_info "Using provided study ID: $STUDY_ID"
else
    print_info "No study ID provided, will use most recent study"
    STUDY_ID=""
fi

# Run the comprehensive test
python test_translation_embedding_system.py $STUDY_ID

# Step 6: Additional manual tests
echo ""
echo "=========================================="
echo "📋 MANUAL TESTING OPTIONS"
echo "=========================================="
echo ""
echo "1. Test translation service directly:"
echo "   python test_local_translation.py"
echo ""
echo "2. Test API endpoint with curl:"
echo "   curl -X POST http://localhost:8001/api/translate-study \\"
echo "     -H 'Content-Type: application/json' \\"
echo "     -d '{\"study_id\": \"YOUR_STUDY_ID\", \"study_language\": \"en\"}'"
echo ""
echo "3. Check translation status:"
echo "   curl http://localhost:8001/api/translation-status/YOUR_STUDY_ID"
echo ""
echo "4. Monitor API server logs:"
echo "   tail -f api_server.log"
echo ""
echo "5. Check database for translations:"
echo "   psql or use Supabase dashboard to query:"
echo "   - studies_questions_translations table"
echo "   - studies_questions_embeddings table"
echo ""

# Cleanup function
cleanup() {
    echo ""
    print_info "Cleaning up..."
    if [ -n "$API_PID" ] && kill -0 $API_PID 2>/dev/null; then
        print_info "Stopping API server..."
        kill $API_PID
    fi
}

# Set trap to cleanup on exit
trap cleanup EXIT

# Keep script running for manual testing
echo "=========================================="
print_success "Setup complete! Press Ctrl+C to exit and cleanup"
echo "=========================================="

# Wait for user to exit
while true; do
    sleep 1
done