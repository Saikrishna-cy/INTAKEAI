-- Test script to verify the translation trigger is working
-- Run this after deploying the trigger to test it

-- First, check if the trigger exists
SELECT 
    tgname as trigger_name,
    tgrelid::regclass as table_name,
    tgenabled as enabled
FROM pg_trigger 
WHERE tgname = 'study_translation_trigger';

-- Check if the pg_net extension is installed
SELECT * FROM pg_extension WHERE extname = 'pg_net';

-- Test the manual trigger function (replace with an actual study ID)
-- This will attempt to call your backend API
-- SELECT manually_trigger_translation('your-actual-study-uuid-here');

-- View recent HTTP requests made by pg_net (if available)
-- This shows if the trigger is attempting to make HTTP calls
SELECT 
    id,
    method,
    url,
    status,
    created_at
FROM net._http_response
ORDER BY created_at DESC
LIMIT 10;

-- Check the backend URL setting
SELECT current_setting('app.backend_url', true) as backend_url;