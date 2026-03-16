-- Per-utterance sentiment scores for each participant session
CREATE TABLE IF NOT EXISTS interview_sentiment_results (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    participant_response_id UUID NOT NULL REFERENCES studies_participant_responses(id) ON DELETE CASCADE,
    study_id                UUID NOT NULL,
    question_index          INTEGER NOT NULL,   -- 1-indexed, matches InterviewContext question numbering
    question_id             UUID,               -- FK to studies_questions (nullable for dynamic questions)
    sentiment_label         TEXT NOT NULL,      -- very_positive / positive / neutral / negative / very_negative
    sentiment_score         FLOAT NOT NULL,     -- -1.0 to +1.0
    confidence              FLOAT NOT NULL,     -- 0.0 to 1.0
    utterance_preview       TEXT,              -- First 80 chars of utterance (sanitized)
    spoken_at               TIMESTAMPTZ,        -- When user spoke (from SentimentResult.timestamp)
    created_at              TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_sentiment_results_participant
    ON interview_sentiment_results(participant_response_id);

CREATE INDEX IF NOT EXISTS idx_sentiment_results_study
    ON interview_sentiment_results(study_id);

-- Per-question aggregated sentiment (one row per question per session)
CREATE TABLE IF NOT EXISTS question_sentiment_aggregates (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    participant_response_id UUID NOT NULL REFERENCES studies_participant_responses(id) ON DELETE CASCADE,
    study_id                UUID NOT NULL,
    question_index          INTEGER NOT NULL,
    question_id             UUID,
    avg_score               FLOAT NOT NULL,     -- Average sentiment score across all utterances for this question
    dominant_label          TEXT NOT NULL,      -- Most frequent label across utterances
    utterance_count         INTEGER NOT NULL,   -- How many utterances contributed
    created_at              TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(participant_response_id, question_index)
);

CREATE INDEX IF NOT EXISTS idx_sentiment_agg_study
    ON question_sentiment_aggregates(study_id);
