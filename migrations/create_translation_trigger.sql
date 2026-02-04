-- Migration to create a trigger that automatically starts background translation
-- when a new study is created
--
-- This trigger will call the backend API to queue translation jobs for new studies
-- The backend endpoint will handle pre-translating questions to common languages

-- Enable required extensions
CREATE EXTENSION IF NOT EXISTS pg_net;

-- Create the trigger function
CREATE OR REPLACE FUNCTION trigger_study_translation()
RETURNS TRIGGER AS $$
DECLARE
    backend_url TEXT;
    request_body JSONB;
    response_id BIGINT;
BEGIN
    -- Get the backend URL from environment or use default
    -- In production, this should be set to your actual backend URL
    backend_url := COALESCE(
        current_setting('app.backend_url', true),
        'https://convo-backend.fly.dev'
    );
    
    -- Prepare the request body
    request_body := jsonb_build_object(
        'study_id', NEW.id,
        'study_language', NEW.language,
        'study_name', NEW.name,
        'created_at', NEW.created_at
    );
    
    -- Make async HTTP POST request to backend translation endpoint
    -- This is fire-and-forget, won't block the study creation
    SELECT net.http_post(
        url := backend_url || '/api/translate-study',
        body := request_body,
        headers := jsonb_build_object(
            'Content-Type', 'application/json',
            'X-Trigger-Source', 'database'
        )
    ) INTO response_id;
    
    -- Log the trigger execution (optional - can be removed in production)
    RAISE NOTICE 'Translation trigger fired for study % with language %', NEW.id, NEW.language;
    
    -- Return NEW to allow the INSERT to complete
    RETURN NEW;
EXCEPTION
    WHEN OTHERS THEN
        -- Log error but don't fail the study creation
        RAISE WARNING 'Translation trigger error for study %: %', NEW.id, SQLERRM;
        RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Create the trigger on the studies table
DROP TRIGGER IF EXISTS study_translation_trigger ON studies;

CREATE TRIGGER study_translation_trigger
    AFTER INSERT ON studies
    FOR EACH ROW
    EXECUTE FUNCTION trigger_study_translation();

-- Add comment for documentation
COMMENT ON TRIGGER study_translation_trigger ON studies IS 
    'Automatically triggers background translation of study questions to common languages when a new study is created';

-- Create a function to manually trigger translation for existing studies (optional utility)
CREATE OR REPLACE FUNCTION manually_trigger_translation(study_uuid UUID)
RETURNS VOID AS $$
DECLARE
    study_record RECORD;
    backend_url TEXT;
    request_body JSONB;
    response_id BIGINT;
BEGIN
    -- Get study details
    SELECT id, language, name, created_at 
    INTO study_record
    FROM studies 
    WHERE id = study_uuid;
    
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Study % not found', study_uuid;
    END IF;
    
    -- Get backend URL
    backend_url := COALESCE(
        current_setting('app.backend_url', true),
        'https://convo-backend.fly.dev'
    );
    
    -- Prepare request
    request_body := jsonb_build_object(
        'study_id', study_record.id,
        'study_language', study_record.language,
        'study_name', study_record.name,
        'created_at', study_record.created_at,
        'manual_trigger', true
    );
    
    -- Make request
    SELECT net.http_post(
        url := backend_url || '/api/translate-study',
        body := request_body,
        headers := jsonb_build_object(
            'Content-Type', 'application/json',
            'X-Trigger-Source', 'manual'
        )
    ) INTO response_id;
    
    RAISE NOTICE 'Translation triggered manually for study %', study_uuid;
END;
$$ LANGUAGE plpgsql;

-- Grant necessary permissions (adjust based on your database roles)
-- GRANT EXECUTE ON FUNCTION trigger_study_translation() TO your_app_role;
-- GRANT EXECUTE ON FUNCTION manually_trigger_translation(UUID) TO your_app_role;

-- To apply this migration:
-- psql $DATABASE_URL < migrations/create_translation_trigger.sql
--
-- To rollback:
-- DROP TRIGGER IF EXISTS study_translation_trigger ON studies;
-- DROP FUNCTION IF EXISTS trigger_study_translation();
-- DROP FUNCTION IF EXISTS manually_trigger_translation(UUID);