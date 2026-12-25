-- Pinoy Videoke 3.0 schema. Run once in the Supabase SQL Editor.
-- Only the server (secret key) can read or write these.

create table if not exists public.access_codes (
  id uuid primary key default gen_random_uuid(),
  code_hash text not null unique check (code_hash ~ '^[0-9a-f]{64}$'),
  label text not null default 'Karaoke User',
  is_active boolean not null default true,
  expires_at timestamptz,
  created_at timestamptz not null default now()
);

create table if not exists public.developer_settings (
  id smallint primary key default 1 check (id = 1),
  developer_email text not null check (developer_email like '%_@_%')
);

create table if not exists public.feedback (
  id uuid primary key default gen_random_uuid(),
  report_type text not null
    check (report_type in ('bug','suggestion','playback','account','other')),
  title varchar(120) not null,
  description varchar(5000) not null,
  status text not null default 'new'
    check (status in ('new','reviewing','resolved','closed')),
  email_sent boolean not null default false,
  created_at timestamptz not null default now()
);

create table if not exists public.rate_limits (
  id bigint generated always as identity primary key,
  scope text not null,
  key_hash text not null,
  created_at timestamptz not null default now()
);
create index if not exists rate_limits_lookup
  on public.rate_limits (scope, key_hash, created_at);

alter table public.access_codes enable row level security;
alter table public.developer_settings enable row level security;
alter table public.feedback enable row level security;
alter table public.rate_limits enable row level security;

revoke all on public.access_codes, public.developer_settings,
  public.feedback, public.rate_limits from anon, authenticated;
grant select, insert, update, delete on public.access_codes,
  public.developer_settings, public.feedback, public.rate_limits to service_role;

create or replace function public.check_rate_limit(
  p_scope text, p_key_hash text, p_max int, p_window_seconds int
) returns boolean
language plpgsql security definer set search_path = ''
as $$
declare v_count int;
begin
  if p_key_hash is null or length(p_key_hash) < 32 then
    return false;
  end if;
  perform pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtext(p_scope || ':' || p_key_hash));
  delete from public.rate_limits
    where created_at < pg_catalog.now() - interval '1 day';
  select count(*) into v_count from public.rate_limits
    where scope = p_scope and key_hash = p_key_hash
      and created_at > pg_catalog.now()
        - pg_catalog.make_interval(secs => p_window_seconds);
  if v_count >= p_max then
    return false;
  end if;
  insert into public.rate_limits (scope, key_hash) values (p_scope, p_key_hash);
  return true;
end $$;

-- Admin helper, run from the SQL Editor. The plain code is never stored.
create or replace function public.add_access_code(
  p_code text, p_label text default 'Karaoke User',
  p_expires_at timestamptz default null
) returns uuid
language plpgsql security definer set search_path = ''
as $$
declare v_id uuid;
begin
  if p_code is null or p_code !~ '^[0-9]{6,12}$' then
    raise exception 'Code must be 6 to 12 digits';
  end if;
  insert into public.access_codes (code_hash, label, expires_at)
  values (
    pg_catalog.encode(pg_catalog.sha256(pg_catalog.convert_to(p_code, 'UTF8')), 'hex'),
    p_label, p_expires_at)
  returning id into v_id;
  return v_id;
end $$;

revoke all on function public.check_rate_limit(text,text,int,int)
  from public, anon, authenticated;
revoke all on function public.add_access_code(text,text,timestamptz)
  from public, anon, authenticated;
grant execute on function public.check_rate_limit(text,text,int,int) to service_role;
