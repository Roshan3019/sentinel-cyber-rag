-- Sentinel RAG persistent cloud schema for Supabase (PostgreSQL)
-- Run this once in your Supabase project's SQL Editor.

create table if not exists public.documents (
    id text primary key,
    workspace_id text not null default 'default',
    filename text not null,
    sha256 text not null,
    media_type text not null,
    created_at timestamptz not null default now(),
    char_count integer not null,
    chunk_count integer not null,
    unique (workspace_id, sha256)
);

create table if not exists public.chunks (
    id text primary key,
    document_id text not null references public.documents(id) on delete cascade,
    workspace_id text not null default 'default',
    ordinal integer not null,
    page integer,
    section text,
    content text not null,
    unique (document_id, ordinal)
);

create table if not exists public.audit_events (
    id bigserial primary key,
    created_at timestamptz not null default now(),
    workspace_id text not null default 'default',
    action text not null,
    status text not null,
    detail jsonb not null default '{}'::jsonb
);

create index if not exists idx_documents_workspace on public.documents(workspace_id);
create index if not exists idx_chunks_workspace on public.chunks(workspace_id);
create index if not exists idx_chunks_document on public.chunks(document_id);
