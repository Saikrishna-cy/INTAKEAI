-- Migration: Add sentiment analysis and branching support
-- Run this migration against your Supabase database

-- 1. Add branching rules column to studies_questions
ALTER TABLE studies_questions
ADD COLUMN IF NOT EXISTS branching_rules JSONB DEFAULT '[]'::jsonb;

COMMENT ON COLUMN studies_questions.branching_rules IS 'JSON array of branching rules for conditional question flow';

-- 2. Create table for per-utterance sentiment results
CREATE TABLE IF NOT EXISTS interview_sentiment_results (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    participant_response_id UUID REFERENCES studies_participant_responses(id) ON DELETE CASCADE,
    question_index INTEGER,
    sentiment_label VARCHAR(20) NOT NULL,
    sentiment_score DECIMAL(4,3) NOT NULL,
    confidence DECIMAL(4,3) NOT NULL,
    utterance_preview TEXT,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_sentiment_response
    ON interview_sentiment_results(participant_response_id);

CREATE INDEX IF NOT EXISTS idx_sentiment_question
    ON interview_sentiment_results(participant_response_id, question_index);

-- 3. Create table for question-level sentiment aggregates
CREATE TABLE IF NOT EXISTS question_sentiment_aggregates (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    study_id UUID REFERENCES studies(id) ON DELETE CASCADE,
    question_id UUID REFERENCES studies_questions(id) ON DELETE CASCADE,
    question_index INTEGER,
    avg_sentiment_score DECIMAL(4,3),
    dominant_label VARCHAR(20),
    response_count INTEGER DEFAULT 0,
    updated_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_sentiment_agg_study
    ON question_sentiment_aggregates(study_id);

-- 4. Enable RLS (Row Level Security) on new tables
ALTER TABLE interview_sentiment_results ENABLE ROW LEVEL SECURITY;
ALTER TABLE question_sentiment_aggregates ENABLE ROW LEVEL SECURITY;

-- 5. RLS policies (adjust based on your auth setup)
CREATE POLICY "Users can view sentiment for their studies"
    ON interview_sentiment_results FOR SELECT
    USING (
        participant_response_id IN (
            SELECT id FROM studies_participant_responses
            WHERE study_id IN (
                SELECT id FROM studies WHERE account_id = auth.uid()
            )
        )
    );

CREATE POLICY "Users can view sentiment aggregates for their studies"
    ON question_sentiment_aggregates FOR SELECT
    USING (
        study_id IN (
            SELECT id FROM studies WHERE account_id = auth.uid()
        )
    );
