-- Personas, one login each, so a query can never switch to another persona's role.
-- Roles belong to the whole PostgreSQL server; the rest is per database. Safe to run again.
-- Table and column grants and row policies are applied by dbt after each build
-- (warehouse/macros/security.sql), because rebuilding a table drops them.

do $$
declare
    persona text;
begin
    foreach persona in array array['edi_analyst', 'edi_finance', 'edi_regional_sp'] loop
        if not exists (select from pg_roles where rolname = persona) then
            execute format('create role %I login', persona);
        end if;
        execute format('alter role %I password %L', persona, current_setting('edi.role_password'));
        -- Every query runs in a read-only transaction with a time limit.
        execute format('alter role %I set default_transaction_read_only = on', persona);
        execute format('alter role %I set statement_timeout = %L', persona, '10s');
        execute format('alter role %I connection limit 5', persona);
    end loop;
end
$$;

-- Nothing in raw or staging, nothing created by default.
revoke all on schema public from public;
create schema if not exists marts;
create schema if not exists security;
grant usage on schema marts to edi_analyst, edi_finance, edi_regional_sp;
grant usage on schema security to edi_regional_sp;

-- Which seller region each regional login may see; row policies read it.
create table if not exists security.regions (role_name text primary key, seller_state text not null);
insert into security.regions values ('edi_regional_sp', 'SP')
    on conflict (role_name) do update set seller_state = excluded.seller_state;
grant select on security.regions to edi_regional_sp;
