create table if not exists public.profiles (
  id uuid primary key references auth.users (id) on delete cascade,
  role text not null default 'user' check (role in ('user', 'admin')),
  created_at timestamptz not null default now()
);

create table if not exists public.conversations (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users (id) on delete cascade,
  title text not null default 'Nuova chat',
  created_at timestamptz not null default now()
);

create table if not exists public.messages (
  id bigint generated always as identity primary key,
  conversation_id uuid not null references public.conversations (id) on delete cascade,
  owner_id uuid not null references auth.users (id) on delete cascade,
  role text not null check (role in ('user', 'assistant')),
  content text not null check (char_length(content) between 1 and 12000),
  created_at timestamptz not null default now()
);

create index if not exists conversations_owner_created
  on public.conversations (owner_id, created_at desc);
create index if not exists messages_conversation_created
  on public.messages (conversation_id, created_at);

create or replace function public.create_profile_for_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.profiles (id, role) values (new.id, 'user');
  return new;
end;
$$;

drop trigger if exists hosted_dashboard_create_profile on auth.users;
create trigger hosted_dashboard_create_profile
  after insert on auth.users
  for each row execute procedure public.create_profile_for_new_user();
revoke all on function public.create_profile_for_new_user() from public, anon, authenticated;

alter table public.profiles enable row level security;
alter table public.conversations enable row level security;
alter table public.messages enable row level security;

grant select on public.profiles to authenticated;
grant select, insert, update, delete on public.conversations to authenticated;
grant select on public.messages to authenticated;
grant select on public.profiles, public.conversations to service_role;
grant select, insert on public.messages to service_role;
grant usage, select on sequence public.messages_id_seq to service_role;

drop policy if exists "read own profile" on public.profiles;
create policy "read own profile" on public.profiles
  for select to authenticated using (id = (select auth.uid()));

drop policy if exists "read own conversations" on public.conversations;
create policy "read own conversations" on public.conversations
  for select to authenticated using (owner_id = (select auth.uid()));
drop policy if exists "create own conversations" on public.conversations;
create policy "create own conversations" on public.conversations
  for insert to authenticated with check (owner_id = (select auth.uid()));
drop policy if exists "rename own conversations" on public.conversations;
create policy "rename own conversations" on public.conversations
  for update to authenticated
  using (owner_id = (select auth.uid()))
  with check (owner_id = (select auth.uid()));
drop policy if exists "delete own conversations" on public.conversations;
create policy "delete own conversations" on public.conversations
  for delete to authenticated using (owner_id = (select auth.uid()));

drop policy if exists "read own messages" on public.messages;
create policy "read own messages" on public.messages
  for select to authenticated
  using (
    owner_id = (select auth.uid())
    and exists (
      select 1 from public.conversations c
      where c.id = conversation_id and c.owner_id = (select auth.uid())
    )
  );

create table if not exists public.remote_commands (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users (id) on delete cascade,
  kind text not null check (kind in (
    'assistant_message', 'screen_capture', 'pointer', 'volume',
    'wake', 'sleep', 'power'
  )),
  payload jsonb not null default '{}'::jsonb,
  status text not null default 'pending'
    check (status in ('pending', 'processing', 'completed')),
  result jsonb,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null default (now() + interval '90 seconds'),
  claimed_at timestamptz,
  completed_at timestamptz
);
alter table public.remote_commands
  add column if not exists expires_at timestamptz not null default (now() + interval '90 seconds');

create index if not exists remote_commands_pending
  on public.remote_commands (created_at)
  where status = 'pending';
create index if not exists remote_commands_owner_created
  on public.remote_commands (owner_id, created_at desc);

alter table public.remote_commands enable row level security;
revoke all on public.remote_commands from public, anon, authenticated;
grant select, insert, update on public.remote_commands to service_role;

create or replace function public.claim_next_hosted_command()
returns setof public.remote_commands
language plpgsql
security definer
set search_path = ''
as $$
declare
  claimed public.remote_commands;
begin
  update public.remote_commands
  set status = 'completed',
      payload = '{}'::jsonb,
      result = '{"ok":false,"error":"Command expired while the PC was processing it."}'::jsonb,
      completed_at = now()
  where status = 'processing' and claimed_at < now() - interval '10 minutes';

  update public.remote_commands
  set payload = '{}'::jsonb, result = null
  where status = 'completed'
    and completed_at < now() - interval '10 minutes'
    and (payload <> '{}'::jsonb or result is not null);

  update public.remote_commands
  set status = 'completed',
      payload = '{}'::jsonb,
      result = '{"ok":false,"error":"Command expired before the PC received it."}'::jsonb,
      completed_at = now()
  where status = 'pending' and expires_at <= now();

  select * into claimed
  from public.remote_commands
  where status = 'pending' and expires_at > now()
  order by created_at
  limit 1
  for update skip locked;

  if claimed.id is null then
    return;
  end if;

  update public.remote_commands
  set status = 'processing', claimed_at = now()
  where id = claimed.id
  returning * into claimed;

  return next claimed;
end;
$$;
revoke all on function public.claim_next_hosted_command() from public, anon, authenticated;
grant execute on function public.claim_next_hosted_command() to service_role;

create or replace function public.consume_hosted_command_result(p_command_id uuid)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  command_row public.remote_commands;
begin
  if auth.uid() is null or coalesce(auth.jwt() ->> 'aal', '') <> 'aal2' then
    raise exception 'Admin MFA is required.';
  end if;

  if not exists (
    select 1 from public.profiles p
    where p.id = auth.uid() and p.role = 'admin'
  ) then
    raise exception 'Admin access required.';
  end if;

  select * into command_row
  from public.remote_commands
  where id = p_command_id and owner_id = auth.uid();
  if not found then
    return null;
  end if;

  if command_row.status = 'completed' and command_row.result is not null then
    update public.remote_commands
    set payload = '{}'::jsonb, result = null
    where id = p_command_id and owner_id = auth.uid();
  end if;

  return jsonb_build_object('status', command_row.status, 'result', command_row.result);
end;
$$;
revoke all on function public.consume_hosted_command_result(uuid) from public, anon;
grant execute on function public.consume_hosted_command_result(uuid) to authenticated;
