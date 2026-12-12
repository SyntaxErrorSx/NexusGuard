-- NexusGuard v4 | ejecutar en SQL Editor del NUEVO proyecto.
-- No borra datos. Repetible. Una fila por documento y namespace.
begin;
do $$
declare t text;
begin
  foreach t in array array['ng_config','ng_moderation','ng_community','ng_economy','ng_backups','ng_activity']
  loop
    execute format('create table if not exists public.%I (
      namespace text not null check (length(namespace) between 1 and 64),
      name text not null check (length(name) between 1 and 200),
      data jsonb not null,
      updated_at timestamptz not null default now(),
      primary key (namespace,name)
    )',t);
    execute format('alter table public.%I enable row level security',t);
    execute format('revoke all on table public.%I from public, anon, authenticated',t);
    execute format('grant select, insert, update on table public.%I to service_role',t);
  end loop;
end $$;
commit;
notify pgrst, 'reload schema';
