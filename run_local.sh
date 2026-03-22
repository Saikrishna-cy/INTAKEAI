#!/bin/bash

# Script to run the agent locally with common configurations

echo "🚀 Convo Local Agent Launcher"
echo "=============================="
echo ""

# Default values
MODE="flexible"
EMBEDDINGS=""
PORT=8080

# Parse arguments
while [[ $# -gt 0 ]]; do
    case $1 in
        --strict)
            MODE="strict"
            shift
            ;;
        --embeddings)
            EMBEDDINGS="$2"
            shift 2
            ;;
        --port)
            PORT="$2"
            shift 2
            ;;
        --help)
            echo "Usage: ./run_local.sh [options]"
            echo ""
            echo "Options:"
            echo "  --strict         Only accept local requests (reject production)"
            echo "  --embeddings     Set embedding provider (local|openai|hybrid)"
            echo "  --port          Set port (default: 8080)"
            echo "  --help          Show this help message"
            echo ""
            echo "Examples:"
            echo "  ./run_local.sh                    # Flexible mode, default settings"
            echo "  ./run_local.sh --strict           # Strict local-only mode"
            echo "  ./run_local.sh --embeddings local # Use local embeddings"
            echo ""
            exit 0
            ;;
        *)
            echo "Unknown option: $1"
            echo "Use --help for usage information"
            exit 1
            ;;
    esac
done

# Build command
CMD="venv/bin/python3 agent_local.py --port $PORT"

if [ "$MODE" = "strict" ]; then
    CMD="$CMD --strict"
    echo "🔒 Mode: STRICT (local requests only)"
else
    echo "🔓 Mode: FLEXIBLE (accepts all requests)"
fi

if [ -n "$EMBEDDINGS" ]; then
    CMD="$CMD --embeddings $EMBEDDINGS"
    echo "📊 Embeddings: $EMBEDDINGS"
else
    echo "📊 Embeddings: Using environment default"
fi

echo "🔌 Port: $PORT"
echo ""
echo "Starting agent with command:"
echo "  $CMD"
echo ""
echo "💡 TIP: Configure your frontend to set {\"local_agent\": true} in room metadata"
echo "        See frontend_local_config.md for details"
echo ""
echo "----------------------------------------"
echo ""

# Run the agent
exec $CMD