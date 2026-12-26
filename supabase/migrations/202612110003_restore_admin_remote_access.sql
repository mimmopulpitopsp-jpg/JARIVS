update public.remote_commands command
set status = 'completed',
    payload = '{}'::jsonb,
    result = '{"ok":false,"error":"Hosted PC control is restricted to admin MFA."}'::jsonb,
    completed_at = now()
where status = 'pending'
  and not exists (
    select 1 from public.profiles p
    where p.id = command.owner_id and p.role = 'admin'
  );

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
