-- V13.2: ejecutar en SQL Editor del proyecto existente (rol postgres).
-- Repetible: no borra ni modifica registros existentes.
begin;
-- Tokens never appear in plaintext: ciphertext is authenticated Fernet encryption.
create table if not exists public.ng_social_oauth (
  namespace text not null,
  guild_id text not null check (guild_id ~ '^[0-9]{15,22}$'),
  connection_id text not null check (connection_id ~ '^oauth-[0-9a-f]{32}$'),
  ciphertext text not null,
  primary key (namespace,guild_id,connection_id)
);
-- One OAuth grant per social account/installation, to prevent refresh rotation conflicts.
create unique index if not exists ng_social_oauth_grant_unique on public.ng_social_oauth(namespace,connection_id);
alter table public.ng_social_oauth enable row level security;
revoke all on public.ng_social_oauth from public, anon, authenticated;
grant usage on schema public to service_role;
grant select, insert, update, delete on public.ng_social_oauth to service_role;
commit;
notify pgrst, 'reload schema';

-- Diagnóstico sin consultar credenciales ni registros de clientes.
select to_regclass('public.ng_social_oauth') as tabla,
       has_table_privilege('service_role','public.ng_social_oauth','SELECT') as backend_lectura,
       has_table_privilege('service_role','public.ng_social_oauth','INSERT') as backend_creacion,
       has_table_privilege('service_role','public.ng_social_oauth','UPDATE') as backend_actualizacion,
       has_table_privilege('service_role','public.ng_social_oauth','DELETE') as backend_desconexion,
       has_table_privilege('anon','public.ng_social_oauth','SELECT') as anon_lectura,
       has_table_privilege('authenticated','public.ng_social_oauth','SELECT') as usuario_lectura,
       (select relrowsecurity from pg_class where oid = 'public.ng_social_oauth'::regclass) as rls_activo;

