#!/bin/bash

echo "🚀 Starting Translation API locally on port 8001..."
echo ""
echo "The API will be available at:"
echo "  http://localhost:8001/api/translate-study"
echo "  http://localhost:8001/health"
echo ""
echo "Press Ctrl+C to stop"
echo ""

# Run the API server
python api_translation.py