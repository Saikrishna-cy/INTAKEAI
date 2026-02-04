-- Creates a cache table for per-question embeddings by study, language, and model
-- One row per (study_id, question_id, target_language, model)

create table if not exists public.studies_questions_embeddings (
  study_id uuid not null,
  question_id uuid not null,
  target_language text not null,
  provider text not null,
  model text not null,
  text_checksum text not null,
  embedding jsonb not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint studies_questions_embeddings_pk primary key (study_id, question_id, target_language, model)
);

create index if not exists studies_questions_embeddings_study_idx
  on public.studies_questions_embeddings (study_id, target_language, model);

-- Optional trigger to auto-update updated_at
create or replace function public.set_updated_at()
returns trigger language plpgsql as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

drop trigger if exists set_updated_at on public.studies_questions_embeddings;
create trigger set_updated_at
before update on public.studies_questions_embeddings
for each row execute function public.set_updated_at();

