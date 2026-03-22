-- Create Analysis_Participant and Analysis_questions tables if they do not exist,
-- and add the unique indexes required for upsert on_conflict to work.
-- Safe to run against a Supabase instance where these tables were created manually.

create table if not exists public."Analysis_Participant" (
    id               bigint generated always as identity primary key,
    "Participant_id" uuid        not null,
    sentiment        numeric     not null default 0,
    created_at       timestamptz not null default now()
);

create unique index if not exists uq_analysis_participant_participant_id
    on public."Analysis_Participant" ("Participant_id");

create index if not exists idx_analysis_participant_participant_id
    on public."Analysis_Participant" ("Participant_id");


create table if not exists public."Analysis_questions" (
    id               bigint generated always as identity primary key,
    "Participant_id" uuid        not null,
    question_id      uuid        not null,
    "Sentiment"      numeric     not null default 0,
    created_at       timestamptz not null default now()
);

create unique index if not exists uq_analysis_questions_participant_question
    on public."Analysis_questions" ("Participant_id", question_id);

create index if not exists idx_analysis_questions_participant_id
    on public."Analysis_questions" ("Participant_id");

create index if not exists idx_analysis_questions_question_id
    on public."Analysis_questions" (question_id);
