-- Highlight reels and clips persistence
-- Created: 2026-03-18

create extension if not exists pgcrypto;

create table if not exists public.highlight_reels (
    id uuid primary key default gen_random_uuid(),
    account_id uuid not null,
    user_id uuid not null,
    study_id uuid null,
    conversation_id text null,
    name text not null,
    description text null,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),

    constraint highlight_reels_name_not_empty
        check (char_length(btrim(name)) > 0),
    constraint highlight_reels_name_max_len
        check (char_length(name) <= 200),
    constraint highlight_reels_description_max_len
        check (description is null or char_length(description) <= 1000)
);

create index if not exists idx_highlight_reels_account_id
    on public.highlight_reels(account_id);

create index if not exists idx_highlight_reels_user_id
    on public.highlight_reels(user_id);

create index if not exists idx_highlight_reels_study_id
    on public.highlight_reels(study_id);

create index if not exists idx_highlight_reels_conversation_id
    on public.highlight_reels(conversation_id);

create index if not exists idx_highlight_reels_updated_at
    on public.highlight_reels(updated_at desc);


create table if not exists public.highlight_clips (
    id uuid primary key default gen_random_uuid(),
    highlight_reel_id uuid not null references public.highlight_reels(id) on delete cascade,
    account_id uuid not null,
    selected_text text not null,
    source_url text null,
    source_type text null,
    video_start_time double precision null,
    video_end_time double precision null,
    context_before text null,
    context_after text null,
    source_metadata jsonb not null default '{}'::jsonb,
    order_index integer not null default 0,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),

    constraint highlight_clips_selected_text_not_empty
        check (char_length(btrim(selected_text)) > 0),
    constraint highlight_clips_order_index_non_negative
        check (order_index >= 0),
    constraint highlight_clips_video_start_non_negative
        check (video_start_time is null or video_start_time >= 0),
    constraint highlight_clips_video_end_non_negative
        check (video_end_time is null or video_end_time >= 0),
    constraint highlight_clips_video_range_valid
        check (
            video_start_time is null
            or video_end_time is null
            or video_end_time >= video_start_time
        ),
    constraint highlight_clips_source_type_valid
        check (
            source_type is null
            or source_type in ('video', 'transcript', 'analysis', 'quote')
        )
);

create index if not exists idx_highlight_clips_reel_id
    on public.highlight_clips(highlight_reel_id);

create index if not exists idx_highlight_clips_account_id
    on public.highlight_clips(account_id);

create index if not exists idx_highlight_clips_order_index
    on public.highlight_clips(highlight_reel_id, order_index);

create index if not exists idx_highlight_clips_source_type
    on public.highlight_clips(source_type);

create unique index if not exists uq_highlight_clips_reel_order
    on public.highlight_clips(highlight_reel_id, order_index);


create or replace function public.set_updated_at()
returns trigger
language plpgsql
as $$
begin
    new.updated_at = now();
    return new;
end;
$$;

drop trigger if exists trg_highlight_reels_updated_at on public.highlight_reels;
create trigger trg_highlight_reels_updated_at
before update on public.highlight_reels
for each row
execute function public.set_updated_at();

drop trigger if exists trg_highlight_clips_updated_at on public.highlight_clips;
create trigger trg_highlight_clips_updated_at
before update on public.highlight_clips
for each row
execute function public.set_updated_at();