-- =====================================================================
-- Cadence: AI-Powered Adaptive Learning & Study Management Platform
-- Supabase PostgreSQL + pgvector + Storage + Row-Level Security Schema
-- =====================================================================
-- Run this script once in the Supabase SQL Editor.

-- 1. Enable required extensions
create extension if not exists "pgcrypto";
create extension if not exists "vector";

-- 2. User profiles (extends auth.users)
create table if not exists public.profiles (
    id uuid primary key references auth.users(id) on delete cascade,
    email text not null,
    display_name text not null default '',
    exam_date date,
    daily_study_minutes integer not null default 90 check (daily_study_minutes between 15 and 600),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer set search_path = public
as $$
begin
    insert into public.profiles (id, email, display_name)
    values (
        new.id,
        coalesce(new.email, ''),
        coalesce(new.raw_user_meta_data ->> 'display_name', split_part(coalesce(new.email, ''), '@', 1))
    )
    on conflict (id) do nothing;
    return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
    after insert on auth.users
    for each row execute procedure public.handle_new_user();

-- 3. Study materials metadata
create table if not exists public.materials (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    title text not null,
    source_type text not null check (source_type in ('pdf', 'docx', 'txt', 'text')),
    original_filename text,
    storage_path text,
    mime_type text,
    size_bytes integer not null default 0,
    char_count integer not null default 0,
    word_count integer not null default 0,
    page_count integer not null default 1,
    chunk_count integer not null default 0,
    topic_tags jsonb not null default '[]'::jsonb,
    content_preview text not null default '',
    full_text text not null default '',
    embedding_provider text not null default 'gemini',
    embedding_dim integer not null default 768,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index if not exists idx_materials_user_created
    on public.materials(user_id, created_at desc);

-- 4. Document chunks + pgvector embeddings (768-dim matches Gemini output_dimensionality=768)
create table if not exists public.document_chunks (
    id uuid primary key default gen_random_uuid(),
    material_id uuid not null references public.materials(id) on delete cascade,
    user_id uuid not null references auth.users(id) on delete cascade,
    chunk_index integer not null,
    heading text not null default '',
    content text not null,
    token_count integer not null default 0,
    embedding vector(768),
    metadata jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now(),
    unique (material_id, chunk_index)
);

create index if not exists idx_document_chunks_user_material
    on public.document_chunks(user_id, material_id, chunk_index);

create index if not exists idx_document_chunks_embedding_hnsw
    on public.document_chunks
    using hnsw (embedding vector_cosine_ops)
    with (m = 16, ef_construction = 64);

-- 5. Generated structured summaries
create table if not exists public.summaries (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    material_ids jsonb not null default '[]'::jsonb,
    topic_focus text not null default '',
    title text not null,
    overview text not null default '',
    key_concepts jsonb not null default '[]'::jsonb,
    definitions jsonb not null default '[]'::jsonb,
    fundamental_principles jsonb not null default '[]'::jsonb,
    revision_points jsonb not null default '[]'::jsonb,
    source_chunks jsonb not null default '[]'::jsonb,
    llm_provider text not null default '',
    llm_model text not null default '',
    created_at timestamptz not null default now()
);

create index if not exists idx_summaries_user_created
    on public.summaries(user_id, created_at desc);

-- 6. Generated Q&A flashcards
create table if not exists public.flashcards (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    material_id uuid references public.materials(id) on delete set null,
    material_ids jsonb not null default '[]'::jsonb,
    deck_title text not null,
    topic text not null default 'General',
    difficulty text not null default 'medium' check (difficulty in ('easy', 'medium', 'hard')),
    question text not null,
    answer text not null,
    hint text not null default '',
    mastery_status text not null default 'new' check (mastery_status in ('new', 'review', 'mastered')),
    review_count integer not null default 0,
    last_reviewed_at timestamptz,
    source_chunks jsonb not null default '[]'::jsonb,
    llm_provider text not null default '',
    created_at timestamptz not null default now()
);

create index if not exists idx_flashcards_user_difficulty
    on public.flashcards(user_id, difficulty, created_at desc);

-- 7. Generated quizzes
create table if not exists public.quizzes (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    material_ids jsonb not null default '[]'::jsonb,
    title text not null,
    topic_focus text not null default '',
    difficulty text not null default 'medium' check (difficulty in ('easy', 'medium', 'hard', 'mixed')),
    question_types jsonb not null default '["mcq", "true_false", "short_answer"]'::jsonb,
    questions jsonb not null default '[]'::jsonb,
    question_count integer not null default 0,
    source_chunks jsonb not null default '[]'::jsonb,
    llm_provider text not null default '',
    llm_model text not null default '',
    created_at timestamptz not null default now()
);

create index if not exists idx_quizzes_user_created
    on public.quizzes(user_id, created_at desc);

-- 8. Persistent quiz attempts & grading outcomes
create table if not exists public.quiz_attempts (
    id uuid primary key default gen_random_uuid(),
    quiz_id uuid not null references public.quizzes(id) on delete cascade,
    user_id uuid not null references auth.users(id) on delete cascade,
    score_percent numeric(5,2) not null default 0,
    earned_points numeric(6,2) not null default 0,
    total_points numeric(6,2) not null default 0,
    responses jsonb not null default '[]'::jsonb,
    topic_breakdown jsonb not null default '[]'::jsonb,
    weak_topics jsonb not null default '[]'::jsonb,
    strong_topics jsonb not null default '[]'::jsonb,
    duration_seconds integer not null default 0,
    completed_at timestamptz not null default now()
);

create index if not exists idx_quiz_attempts_user_completed
    on public.quiz_attempts(user_id, completed_at desc);

-- 9. Aggregated per-topic mastery state
create table if not exists public.topic_mastery (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    topic text not null,
    attempts integer not null default 0,
    correct_weighted numeric(8,2) not null default 0,
    total_weighted numeric(8,2) not null default 0,
    average_score numeric(5,2) not null default 0,
    status text not null default 'developing' check (status in ('weak', 'developing', 'strong')),
    last_assessed_at timestamptz not null default now(),
    unique (user_id, topic)
);

create index if not exists idx_topic_mastery_user_status
    on public.topic_mastery(user_id, status, average_score asc);

-- 10. Adaptive 7-day study schedules
create table if not exists public.study_schedules (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    title text not null,
    exam_date date,
    daily_minutes integer not null default 90 check (daily_minutes between 15 and 600),
    focus_topics jsonb not null default '[]'::jsonb,
    weak_topics_snapshot jsonb not null default '[]'::jsonb,
    rationale text not null default '',
    days jsonb not null default '[]'::jsonb,
    version integer not null default 1,
    needs_adaptation boolean not null default false,
    adapted_from_attempt_id uuid references public.quiz_attempts(id) on delete set null,
    llm_provider text not null default '',
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index if not exists idx_study_schedules_user_updated
    on public.study_schedules(user_id, updated_at desc);

-- 11. Row-Level Security (strict per-user isolation)
alter table public.profiles enable row level security;
alter table public.materials enable row level security;
alter table public.document_chunks enable row level security;
alter table public.summaries enable row level security;
alter table public.flashcards enable row level security;
alter table public.quizzes enable row level security;
alter table public.quiz_attempts enable row level security;
alter table public.topic_mastery enable row level security;
alter table public.study_schedules enable row level security;

-- Profiles
drop policy if exists "profiles_select_own" on public.profiles;
create policy "profiles_select_own" on public.profiles for select using (auth.uid() = id);
drop policy if exists "profiles_update_own" on public.profiles;
create policy "profiles_update_own" on public.profiles for update using (auth.uid() = id) with check (auth.uid() = id);
drop policy if exists "profiles_insert_own" on public.profiles;
create policy "profiles_insert_own" on public.profiles for insert with check (auth.uid() = id);

-- Helper macro via explicit per-table policies
drop policy if exists "materials_all_own" on public.materials;
create policy "materials_all_own" on public.materials for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

drop policy if exists "chunks_all_own" on public.document_chunks;
create policy "chunks_all_own" on public.document_chunks for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

drop policy if exists "summaries_all_own" on public.summaries;
create policy "summaries_all_own" on public.summaries for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

drop policy if exists "flashcards_all_own" on public.flashcards;
create policy "flashcards_all_own" on public.flashcards for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

drop policy if exists "quizzes_all_own" on public.quizzes;
create policy "quizzes_all_own" on public.quizzes for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

drop policy if exists "attempts_all_own" on public.quiz_attempts;
create policy "attempts_all_own" on public.quiz_attempts for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

drop policy if exists "mastery_all_own" on public.topic_mastery;
create policy "mastery_all_own" on public.topic_mastery for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

drop policy if exists "schedules_all_own" on public.study_schedules;
create policy "schedules_all_own" on public.study_schedules for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

-- 12. Semantic similarity RPC for RAG retrieval (SECURITY INVOKER preserves RLS)
create or replace function public.match_document_chunks(
    query_embedding vector(768),
    match_count integer default 6,
    filter_material_ids uuid[] default null,
    match_threshold double precision default 0.0
)
returns table (
    id uuid,
    material_id uuid,
    chunk_index integer,
    heading text,
    content text,
    token_count integer,
    metadata jsonb,
    similarity double precision
)
language sql
stable
security invoker
as $$
    select
        dc.id,
        dc.material_id,
        dc.chunk_index,
        dc.heading,
        dc.content,
        dc.token_count,
        dc.metadata,
        1 - (dc.embedding <=> query_embedding) as similarity
    from public.document_chunks dc
    where dc.user_id = auth.uid()
      and dc.embedding is not null
      and (filter_material_ids is null or dc.material_id = any(filter_material_ids))
      and (1 - (dc.embedding <=> query_embedding)) >= match_threshold
    order by dc.embedding <=> query_embedding
    limit greatest(1, least(match_count, 30));
$$;

-- 13. Private Supabase Storage bucket & per-user folder policies
insert into storage.buckets (id, name, public)
values ('study-materials', 'study-materials', false)
on conflict (id) do nothing;

drop policy if exists "study_materials_read_own" on storage.objects;
create policy "study_materials_read_own" on storage.objects
    for select using (
        bucket_id = 'study-materials'
        and auth.uid()::text = (storage.foldername(name))[1]
    );

drop policy if exists "study_materials_insert_own" on storage.objects;
create policy "study_materials_insert_own" on storage.objects
    for insert with check (
        bucket_id = 'study-materials'
        and auth.uid()::text = (storage.foldername(name))[1]
    );

drop policy if exists "study_materials_delete_own" on storage.objects;
create policy "study_materials_delete_own" on storage.objects
    for delete using (
        bucket_id = 'study-materials'
        and auth.uid()::text = (storage.foldername(name))[1]
    );

-- 14. Backfill profiles for any auth users created before this schema ran
insert into public.profiles (id, email, display_name)
select
    id,
    coalesce(email, ''),
    coalesce(raw_user_meta_data ->> 'display_name', split_part(coalesce(email, ''), '@', 1))
from auth.users
on conflict (id) do nothing;

-- 15. Ensure authenticated users have role privileges (RLS still restricts every row to auth.uid())
grant usage on schema public to authenticated;
grant select, insert, update, delete on table
    public.profiles,
    public.materials,
    public.document_chunks,
    public.summaries,
    public.flashcards,
    public.quizzes,
    public.quiz_attempts,
    public.topic_mastery,
    public.study_schedules
to authenticated;
grant execute on function public.match_document_chunks(vector, integer, uuid[], double precision) to authenticated;
