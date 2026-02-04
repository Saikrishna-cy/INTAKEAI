#!/bin/bash

# Script to deploy just the translation API endpoint to Fly.io

echo "🚀 Deploying translation API to Fly.io..."

# Create a temporary Dockerfile for the translation API
cat > Dockerfile.translation <<EOF
FROM python:3.11-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy necessary files
COPY api_translation.py .
COPY src/ ./src/
COPY .env.local .env.local

# Run the translation API
CMD ["python", "api_translation.py"]
EOF

echo "📦 Building and deploying to Fly..."

# Deploy to existing Fly app
fly deploy --app convo-backend \
  --dockerfile Dockerfile.translation \
  --strategy immediate

# Clean up
rm Dockerfile.translation

echo "✅ Translation API deployed!"
echo ""
echo "Test it with:"
echo "curl -X POST https://convo-backend.fly.dev/api/translate-study \\"
echo "  -H 'Content-Type: application/json' \\"
echo "  -d '{\"study_id\": \"test\", \"study_language\": \"en\"}'"