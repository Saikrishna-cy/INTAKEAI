-- Align sentiment tables with the runtime expected by PR12.
-- This migration is additive so older columns/data remain intact.

alter table if exists public.interview_sentiment_results
  add column if not exists study_id uuid,
  add column if not exists question_id uuid,
  add column if not exists spoken_at timestamptz;

create index if not exists idx_sentiment_results_participant
  on public.interview_sentiment_results (participant_response_id);

create index if not exists idx_sentiment_results_study
  on public.interview_sentiment_results (study_id);

alter table if exists public.question_sentiment_aggregates
  add column if not exists participant_response_id uuid,
  add column if not exists avg_score numeric,
  add column if not exists utterance_count integer,
  add column if not exists created_at timestamptz default now();

update public.question_sentiment_aggregates
set avg_score = avg_sentiment_score
where avg_score is null
  and avg_sentiment_score is not null;

update public.question_sentiment_aggregates
set utterance_count = response_count
where utterance_count is null
  and response_count is not null;

update public.question_sentiment_aggregates
set created_at = updated_at
where created_at is null
  and updated_at is not null;

create unique index if not exists uq_question_sentiment_aggregates_participant_question
  on public.question_sentiment_aggregates (participant_response_id, question_index);

create index if not exists idx_sentiment_agg_study
  on public.question_sentiment_aggregates (study_id);
