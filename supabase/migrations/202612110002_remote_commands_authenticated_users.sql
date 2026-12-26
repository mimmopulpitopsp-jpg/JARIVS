create or replace function public.consume_hosted_command_result(p_command_id uuid)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  command_row public.remote_commands;
begin
  if auth.uid() is null then
    raise exception 'Sign in is required.';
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
