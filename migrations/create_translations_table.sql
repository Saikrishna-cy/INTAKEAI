-- Migration: Create studies_questions_translations table
-- Purpose: Cache translated questions to avoid runtime translation delays
-- Date: 2025-09-09

-- Create the translations table
CREATE TABLE IF NOT EXISTS studies_questions_translations (
    id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
    question_id UUID NOT NULL REFERENCES studies_questions(id) ON DELETE CASCADE,
    target_language VARCHAR(10) NOT NULL,
    translated_question TEXT NOT NULL,
    original_question TEXT, -- Store original for reference
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    
    -- Ensure unique translations per question/language combination
    UNIQUE(question_id, target_language)
);

-- Create indexes for fast lookups
CREATE INDEX idx_translations_question_lang ON studies_questions_translations(question_id, target_language);
CREATE INDEX idx_translations_question ON studies_questions_translations(question_id);
CREATE INDEX idx_translations_language ON studies_questions_translations(target_language);

-- Add RLS (Row Level Security) policies if needed
ALTER TABLE studies_questions_translations ENABLE ROW LEVEL SECURITY;

-- Create a policy that allows service role to manage translations
CREATE POLICY "Service role can manage translations" ON studies_questions_translations
    FOR ALL
    USING (true)
    WITH CHECK (true);

-- Add trigger to update updated_at timestamp
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ language 'plpgsql';

CREATE TRIGGER update_translations_updated_at BEFORE UPDATE
    ON studies_questions_translations
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- Add comment for documentation
COMMENT ON TABLE studies_questions_translations IS 'Caches translated study questions to improve agent startup performance';
COMMENT ON COLUMN studies_questions_translations.question_id IS 'Reference to the original question';
COMMENT ON COLUMN studies_questions_translations.target_language IS 'Language code (e.g., en, fr, es, zh, ja)';
COMMENT ON COLUMN studies_questions_translations.translated_question IS 'The translated question text';
COMMENT ON COLUMN studies_questions_translations.original_question IS 'Copy of original question for reference';