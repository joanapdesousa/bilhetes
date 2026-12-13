-- Base de dados dos "Seis bilhetes" (Supabase).
-- Antes de carregar em "Run", troca MUDA-ISTO pelo vosso código secreto
-- (uma palavra ou frase que só tu e ele sabem). É esse código que vão
-- escrever na app, uma vez em cada telemóvel.

create table if not exists public.segredo (codigo text not null);
delete from public.segredo;
insert into public.segredo (codigo) values ('MUDA-ISTO');

create table if not exists public.dados (
  id text primary key,
  tipo text not null check (tipo in ('escolha', 'diario', 'usado')),
  dados jsonb not null default '{}'::jsonb,
  apagado boolean not null default false,
  t bigint not null default 0,
  atualizado timestamptz not null default now()
);

-- Ninguém mexe nas tabelas diretamente: só através das duas funções abaixo,
-- e só com o código certo.
alter table public.segredo enable row level security;
alter table public.dados enable row level security;
revoke all on public.segredo from anon, authenticated;
revoke all on public.dados from anon, authenticated;

create or replace function public.ler(codigo text)
returns setof public.dados
language sql stable security definer set search_path = public as $$
  select d.* from public.dados d
  where exists (select 1 from public.segredo s where s.codigo = ler.codigo);
$$;

create or replace function public.gravar(codigo text, linhas jsonb)
returns integer
language plpgsql security definer set search_path = public as $$
declare n integer := 0; l jsonb;
begin
  if not exists (select 1 from public.segredo s where s.codigo = gravar.codigo) then
    raise exception 'codigo errado';
  end if;
  for l in select * from jsonb_array_elements(linhas) loop
    insert into public.dados (id, tipo, dados, apagado, t, atualizado)
    values (l->>'id', l->>'tipo', coalesce(l->'dados', '{}'::jsonb),
            coalesce((l->>'apagado')::boolean, false), coalesce((l->>'t')::bigint, 0), now())
    on conflict (id) do update
      set dados = excluded.dados, apagado = excluded.apagado, t = excluded.t, atualizado = now()
      where public.dados.t <= excluded.t;
    n := n + 1;
  end loop;
  return n;
end $$;

grant usage on schema public to anon;
revoke execute on function public.ler(text) from public;
revoke execute on function public.gravar(text, jsonb) from public;
grant execute on function public.ler(text) to anon;
grant execute on function public.gravar(text, jsonb) to anon;
