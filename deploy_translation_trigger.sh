#!/bin/bash

# Script to deploy the translation trigger to your database
# This creates a trigger that automatically starts background translation
# when new studies are created

echo "🚀 Deploying translation trigger to database..."

# Check if DATABASE_URL is set
if [ -z "$DATABASE_URL" ]; then
    # Try to construct from Supabase credentials
    if [ -n "$SUPABASE_DB_PASSWORD" ]; then
        DATABASE_URL="postgresql://postgres.jdpxiccaufmjpejawnqb:${SUPABASE_DB_PASSWORD}@aws-0-us-west-1.pooler.supabase.com:5432/postgres"
    else
        echo "❌ Error: DATABASE_URL environment variable is not set"
        echo "Please set it using: export DATABASE_URL='your-database-url'"
        echo "Or set SUPABASE_DB_PASSWORD to construct it automatically"
        exit 1
    fi
fi

# Apply the migration
echo "📝 Applying migration: create_translation_trigger.sql"
psql "$DATABASE_URL" < migrations/create_translation_trigger.sql

if [ $? -eq 0 ]; then
    echo "✅ Translation trigger deployed successfully!"
    echo ""
    echo "The database will now automatically trigger translation when studies are created."
    echo ""
    echo "Next steps:"
    echo "1. Deploy the backend API endpoint (api_translation.py)"
    echo "2. Update the backend URL in the database if needed:"
    echo "   psql \$DATABASE_URL -c \"SELECT current_setting('app.backend_url', true);\""
    echo "   psql \$DATABASE_URL -c \"ALTER SYSTEM SET app.backend_url = 'https://your-backend.fly.dev';\""
    echo ""
    echo "To test manually:"
    echo "   psql \$DATABASE_URL -c \"SELECT manually_trigger_translation('study-uuid-here');\""
else
    echo "❌ Failed to deploy translation trigger"
    exit 1
fi