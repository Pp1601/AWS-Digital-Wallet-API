# API de Carteira Digital na AWS - Plano de Implementação

> **Para agentes:** SUB-SKILL OBRIGATÓRIA: usar superpowers:subagent-driven-development (recomendado) ou superpowers:executing-plans para executar este plano tarefa por tarefa. Os passos usam checkbox (`- [ ]`).
>
> **Obrigatório para todo agente que escreve código:** antes de começar cada tarefa, carregar a skill `ponytail:ponytail` (nível `full`) e seguir as regras dela durante toda a implementação: a menor mudança que resolve a tarefa por inteiro, sem abstrações nem dependências que a tarefa não pede. A instrução vale também para subagentes. Ao despachar um implementador, o prompt da tarefa deve trazer a linha "Use a skill ponytail:ponytail ao desenvolver o código.". A ponytail não substitui o TDD nem as Global Constraints deste plano: os testes de cada tarefa continuam obrigatórios.

**Objetivo:** API REST de contas e transferências (banco digital simplificado) com saldo nunca negativo, idempotência, JWT com papel de admin somente leitura, e deploy sob demanda na AWS via Terraform.

**Arquitetura:** FastAPI em camadas (router -> service -> repositório SQLAlchemy) sobre PostgreSQL. Cada operação de dinheiro roda numa única transação com `SELECT ... FOR UPDATE` e grava um registro de idempotência na mesma transação. Na AWS: VPC com sub-redes públicas e privadas, ALB, ECS Fargate e RDS em sub-rede privada; `terraform apply` para subir e `terraform destroy` para derrubar.

**Tech Stack:** Python 3.12, uv, FastAPI, Pydantic v2 + pydantic-settings, SQLAlchemy 2.0 (sync) + psycopg 3, Alembic, PyJWT, pwdlib[argon2], pytest + pytest-cov, ruff, mypy, pre-commit, Docker Compose, Terraform >= 1.10, tflint, GitHub Actions (OIDC), gitleaks.

**Spec:** decisões desta conversa. Primeiro passo da execução: salvar em `docs/superpowers/specs/2026-12-22-carteira-digital-design.md` e copiar este plano para `docs/superpowers/plans/2026-12-22-carteira-digital.md` na branch v0.1.

## Fluxo de branches e versões

- Uma branch por entrega, criada a partir da `main` atualizada: `v0.1`, `v0.2`, `v0.3`, `v0.4`.
- Cada entrega termina com um PR para `main` (CI verde obrigatório), merge, e tag anotada `v0.1.0`, `v0.2.0`, `v0.3.0`, `v0.4.0`.
- A tag usa três números de propósito: uma tag `v0.1` com o mesmo nome da branch `v0.1` deixa o git com referência ambígua.
- A branch seguinte só nasce depois do merge da anterior: `git switch main && git pull && git switch -c v0.2`.
- Ao fim de cada entrega: atualizar README e CHANGELOG.md e escrever o rascunho do post no LinkedIn (antes e depois) em `docs/posts/v0.X.md`.

## Boas práticas (valem para todas as tarefas)

- Toda escrita de código passa pela skill `ponytail:ponytail`, carregada no início de cada tarefa, inclusive pelos subagentes. Antes de cada PR, rodar o `ponytail:ponytail-review` na branch e corrigir o que ele apontar. Rodar também o `ponytail:ponytail-debt` e colar a lista que ele gerar na descrição do PR, numa seção "Dívida técnica". Se a lista vier vazia, escrever "nenhuma". Cada item da lista é resolvido na hora ou registrado no CHANGELOG da entrega como pendência.
- TDD: escrever o teste, ver falhar, implementar o mínimo, ver passar, commitar.
- Commits pequenos no padrão Conventional Commits (`feat:`, `fix:`, `test:`, `chore:`, `docs:`, `ci:`, `infra:`).
- A `main` é protegida: nada entra sem PR e CI verde. Usar o template de PR com o que mudou, como testar e checklist.
- Segredos nunca entram no código nem no histórico: `.env` fica no `.gitignore`, `.env.example` é versionado, e o gitleaks roda no CI e no pre-commit.
- A configuração vem só de variáveis de ambiente via `Settings` (12-factor). Não há valores fixos de URL, segredo ou porta no código.
- Camadas: o router só traduz HTTP, o service guarda a regra de negócio, o repositório faz o acesso ao banco. Os services não importam FastAPI.
- O esquema do banco muda só por migração Alembic. Nunca usar `create_all` fora dos testes.
- Dinheiro é sempre `int` em centavos (`amount_cents`). `float` não aparece em nenhum lugar.
- Erros seguem um formato único: `{"error": {"code": "<snake_case>", "message": "<texto>"}}`.
- Logs em JSON com `request_id` (cabeçalho `X-Request-ID`, gerado se ausente). Nunca logar senha, token ou corpo de requisição de auth.
- Qualidade no CI: `ruff check`, `ruff format --check`, `mypy app` (strict), `pytest --cov=app --cov-fail-under=85`; no Terraform, `terraform fmt -check`, `terraform validate` e `tflint`.
- Dependências fixadas em `uv.lock`, e o Dependabot ligado para pip, actions e terraform.

## Global Constraints

- Moeda única BRL. Valores em centavos, inteiros, com `1 <= amount_cents <= 100_000_000` (R$ 1.000.000,00) por operação.
- `accounts.balance_cents BIGINT NOT NULL CHECK (balance_cents >= 0)`.
- Toda rota que move dinheiro exige o cabeçalho `Idempotency-Key` (1 a 128 caracteres). Sem ele: 400 `idempotency_key_required`.
- A mesma chave com o mesmo corpo devolve a resposta original (mesmo status e corpo) sem mover dinheiro. A mesma chave com corpo diferente devolve 409 `idempotency_key_conflict`.
- Saldo insuficiente: 422 `insufficient_funds`, sem gravar nada. Transferência para a mesma conta: 400 `same_account`.
- O extrato só cresce: `ledger_entries` nunca recebe UPDATE nem DELETE. Invariante: `balance_cents == SUM(ledger_entries.amount_cents)` por conta.
- JWT HS256, `exp` de 30 minutos, claims `sub` (user id) e `role` (`user` | `admin`); segredo em `JWT_SECRET`.
- Usuário comum que acessa recurso de outro recebe 404 (`account_not_found`), nunca 403.
- O admin só consulta: não tem rota de escrita. O primeiro admin é criado por CLI, nunca pelo cadastro público.
- Na AWS, o ambiente é sob demanda: tudo nasce com `terraform apply` e morre com `terraform destroy`, sem recurso cobrado fora do estado (exceto o bucket do state).

## Review Focus

- Transferências cruzadas simultâneas (A->B e B->A ao mesmo tempo) podem causar deadlock. As contas devem ser travadas sempre em ordem crescente de id. O teste fica na Tarefa 6.
- Duplo clique (a mesma `Idempotency-Key` enviada duas vezes em paralelo) deve executar uma vez só, e as duas respostas devem ser iguais. O teste fica na Tarefa 4.
- Valor `10.5`, `"100"`, `0`, negativo ou acima do teto deve dar 422 de validação, sem erro 500. O teste fica na Tarefa 5.
- A mesma chave de idempotência usada por dois usuários diferentes não conflita, porque o escopo é por usuário. O teste fica na Tarefa 10.
- Token expirado, assinatura adulterada ou `sub` de usuário inexistente devem dar 401 `invalid_token`. O teste fica na Tarefa 9.

---

## Estrutura de arquivos

```
app/
  main.py              create_app() -> FastAPI; registra routers, handlers e middleware
  config.py            Settings (DATABASE_URL, JWT_SECRET, LOG_LEVEL, ...)
  db.py                engine, SessionLocal, get_session()
  errors.py            DomainError e subclasses, handler -> formato único
  logging.py           log JSON e middleware de request_id
  models.py            User, Account, Transaction, LedgerEntry, IdempotencyRecord
  idempotency.py       run_idempotent(...)
  accounts/            router.py, service.py, schemas.py
  transfers/           router.py, service.py, schemas.py
  auth/                router.py, service.py, schemas.py, deps.py (get_current_user, require_admin)
  admin/               router.py, service.py, schemas.py
  cli.py               python -m app.cli create-admin
migrations/            Alembic (env.py, versions/)
tests/                 conftest.py, test_*.py por módulo
scripts/               migrate.sh, smoke.sh, concurrency_check.py
infra/
  bootstrap/           bucket S3 do state (aplicado uma vez)
  modules/network, ecr, rds, ecs/
  envs/demo/           main.tf, variables.tf, outputs.tf, backend.tf
.github/
  workflows/ci.yml, deploy.yml, destroy.yml
  pull_request_template.md, dependabot.yml
Dockerfile, docker-compose.yml, pyproject.toml, .env.example, .pre-commit-config.yaml, CHANGELOG.md, README.md
```

---

## Entrega v0.1 (branch `v0.1`): API local, regras de negócio e CI

### Tarefa 1: Esqueleto, qualidade e CI

**Files:** criar `pyproject.toml`, `app/main.py`, `app/config.py`, `app/db.py`, `app/logging.py`, `Dockerfile` (multi-stage, usuário não root), `docker-compose.yml` (serviços `db` postgres:16 e `api`), `.env.example`, `.gitignore`, `.pre-commit-config.yaml` (ruff, gitleaks), `.github/workflows/ci.yml`, `.github/pull_request_template.md`, `.github/dependabot.yml`, `tests/conftest.py`, `tests/test_health.py`.

**Interfaces:**
- Produces: `create_app() -> FastAPI`; `get_session() -> Iterator[Session]`; `Settings` com `database_url: str`, `jwt_secret: str`, `log_level: str = "INFO"`; fixture `client` (TestClient) e fixture `db_session`; o banco de teste vem do `DATABASE_URL` de teste, roda `alembic upgrade head` uma vez por sessão e faz `TRUNCATE ... RESTART IDENTITY CASCADE` entre os testes.

- [ ] Escrever `test_health_ok`: `GET /health` -> 200 `{"status": "ok", "db": "ok"}`.
- [ ] Rodar `uv run pytest tests/test_health.py -v`. Esperado: FAIL.
- [ ] Implementar `/health` com `SELECT 1` e o middleware de `X-Request-ID` (o teste `test_request_id_echoed` confere que o cabeçalho volta na resposta).
- [ ] Rodar `docker compose up -d db && uv run pytest -v`. Esperado: PASS.
- [ ] O CI roda ruff, mypy, pytest com cobertura e gitleaks, com um service container do Postgres 16. Abrir um PR de rascunho para conferir que fica verde.
- [ ] Commit `chore: scaffold project, quality tooling and CI`.

### Tarefa 2: Esquema do banco e migração inicial

**Files:** criar `app/models.py`, `migrations/` (`alembic init`), `migrations/versions/0001_initial.py` e `tests/test_schema.py`.

**Interfaces:**
- Produces:
  - `Account(id: UUID, balance_cents: int, created_at)`.
  - `Transaction(id: int identity, type: "deposit" | "transfer", amount_cents: int, from_account_id: UUID | None, to_account_id: UUID, created_at)`.
  - `LedgerEntry(id: int identity, account_id: UUID, transaction_id: int, amount_cents: int com sinal, created_at)`.
  - `IdempotencyRecord(key: str PK, request_hash: str, status_code: int, response_body: JSONB, created_at)`.
  - CHECKs: saldo `>= 0` e `transactions.amount_cents > 0`.

- [ ] Escrever `test_negative_balance_rejected_by_db` (UPDATE para -1 levanta `IntegrityError`) e `test_non_positive_transaction_amount_rejected_by_db`.
- [ ] Rodar e ver falhar.
- [ ] Escrever os modelos e a migração à mão (revisar o autogenerate, nunca aceitar cego).
- [ ] Rodar `uv run alembic upgrade head && uv run alembic downgrade base && uv run alembic upgrade head`, depois os testes. Esperado: sem erro e PASS.
- [ ] Commit `feat: initial schema with balance and amount constraints`.

### Tarefa 3: Contas (criar e consultar)

**Files:** criar `app/errors.py`, `app/accounts/{router,service,schemas}.py` e `tests/test_accounts.py`.

**Interfaces:**
- Produces:
  - `DomainError(code: str, message: str, status: int)`, com as subclasses `AccountNotFound` (404 `account_not_found`), `InsufficientFunds` (422), `SameAccount` (400), `IdempotencyConflict` (409) e `IdempotencyKeyRequired` (400).
  - `create_account(session) -> Account`.
  - `get_account(session, account_id: UUID) -> Account` (levanta `AccountNotFound`).
  - Rotas: `POST /accounts` -> 201 `{"id", "balance_cents": 0, "created_at"}`; `GET /accounts/{id}` -> 200 com o mesmo formato.

- [ ] Testes: `test_create_account_starts_at_zero`, `test_get_unknown_account_404` (confere o corpo `{"error": {"code": "account_not_found", ...}}`) e `test_get_invalid_uuid_422`.
- [ ] Falhar, implementar, passar.
- [ ] Commit `feat: create and fetch accounts`.

### Tarefa 4: Idempotência

**Files:** criar `app/idempotency.py` e `tests/test_idempotency.py`.

**Interfaces:**
- Produces: `run_idempotent(session, key: str, request_hash: str, action: Callable[[], tuple[int, dict]]) -> tuple[int, dict]` e `hash_request(method: str, path: str, body: dict) -> str` (sha256 do JSON canônico, com `sort_keys`).
- Algoritmo: (1) `INSERT ... ON CONFLICT DO NOTHING` do registro em estado provisório, na mesma transação da ação. Se outra transação estiver com a mesma chave, o INSERT espera o COMMIT dela. (2) Se não inseriu, ler o registro: hash igual devolve `(status_code, response_body)` guardados; hash diferente levanta `IdempotencyConflict`. (3) Se inseriu, rodar `action()`, gravar status e corpo no registro, e o chamador faz o commit. Se a ação levantar um `DomainError`, guardar a resposta de erro também (o mesmo pedido repetido recebe o mesmo erro).

- [ ] Testes:
  - `test_same_key_same_body_returns_stored_response` (a ação é chamada uma vez só).
  - `test_same_key_different_body_conflict_409`.
  - `test_parallel_same_key_runs_once`: duas threads, cada uma com a própria sessão, usam a mesma chave; a ação roda exatamente 1 vez e as duas respostas são iguais.
- [ ] Falhar, implementar, passar.
- [ ] Commit `feat: idempotency records stored in the same transaction`.

### Tarefa 5: Depósitos

**Files:** criar `app/transfers/schemas.py`, modificar `app/accounts/{router,service}.py` e criar `tests/test_deposits.py`.

**Interfaces:**
- Consumes: `run_idempotent`, `hash_request`, `get_account`.
- Produces:
  - `Amount = Annotated[int, Field(strict=True, ge=1, le=100_000_000)]`.
  - `deposit(session, account_id: UUID, amount_cents: int) -> Transaction`: trava a conta com FOR UPDATE, cria a `Transaction` do tipo `deposit` e um `LedgerEntry` de `+amount`, e soma o valor ao saldo.
  - Rota `POST /accounts/{id}/deposits` com o corpo `{"amount_cents"}` -> 201 `{"transaction_id", "type": "deposit", "amount_cents", "balance_cents"}`.

- [ ] Testes:
  - `test_deposit_increases_balance`.
  - `test_deposit_requires_idempotency_key_400`.
  - `test_deposit_replay_does_not_double`: o mesmo POST duas vezes, o saldo sobe uma vez só e os dois corpos são iguais.
  - `test_deposit_invalid_amount_422`, parametrizado com `10.5`, `"100"`, `0`, `-1` e `100_000_001`.
  - `test_deposit_unknown_account_404`.
- [ ] Falhar, implementar, passar.
- [ ] Commit `feat: idempotent deposits`.

### Tarefa 6: Transferências com trava de linha

**Files:** criar `app/transfers/{router,service}.py` e `tests/test_transfers.py`.

**Interfaces:**
- Produces: `transfer(session, from_id: UUID, to_id: UUID, amount_cents: int) -> Transaction`. Rota `POST /transfers` com o corpo `{"from_account_id", "to_account_id", "amount_cents"}` -> 201 `{"transaction_id", "type": "transfer", "amount_cents", "from_balance_cents"}`.
- Regra de trava: `SELECT ... WHERE id IN (a, b) ORDER BY id FOR UPDATE`, sempre em ordem crescente de id, para evitar deadlock. Valida `same_account` antes de travar e o saldo depois de travar. Grava 2 `LedgerEntry` (`-amount` na origem e `+amount` no destino).

- [ ] Testes:
  - `test_transfer_moves_money`.
  - `test_transfer_insufficient_funds_422_and_nothing_written`: os saldos e a contagem de ledger não mudam.
  - `test_transfer_same_account_400`.
  - `test_transfer_unknown_destination_404`.
  - `test_transfer_replay_does_not_double`.
  - `test_concurrent_transfers_never_negative`: saldo de 1000 e 50 threads transferindo 100 cada; exatamente 10 sucessos, 40 respostas `insufficient_funds` e saldo final 0.
  - `test_crossed_transfers_no_deadlock`: 20 pares A->B e B->A em paralelo, todos terminam e a soma total se conserva.
  - `test_ledger_matches_balance`: depois dos testes de concorrência, `balance == SUM(ledger)` em cada conta.
- [ ] Falhar, implementar, passar (rodar os testes de concorrência 5 vezes com `pytest --count=5` usando pytest-repeat para pegar instabilidade).
- [ ] Commit `feat: transfers with ordered row locks`.

### Tarefa 7: Extrato paginado

**Files:** modificar `app/accounts/{router,service,schemas}.py` e criar `tests/test_statement.py`.

**Interfaces:**
- Produces:
  - `get_statement(session, account_id: UUID, limit: int, before_id: int | None) -> list[LedgerEntry]`, em ordem `id DESC`.
  - Rota `GET /accounts/{id}/statement?limit=20&before_id=` (limite entre 1 e 100) -> `{"items": [{"id", "transaction_id", "type", "amount_cents", "created_at"}], "next_before_id": int | null}`.

- [ ] Testes:
  - `test_statement_newest_first`.
  - `test_statement_pagination_no_gaps_or_dups`: 25 lançamentos percorridos em páginas de 10 aparecem completos e sem repetição, mesmo inserindo um novo lançamento entre as páginas.
  - `test_statement_limit_bounds_422`.
- [ ] Falhar, implementar, passar.
- [ ] Commit `feat: paginated account statement`.

### Tarefa 8: Fechamento da v0.1

- [ ] README com: o que o projeto faz, um diagrama Mermaid da arquitetura local, como rodar (`cp .env.example .env && docker compose up`), as rotas com um exemplo de curl, as decisões (centavos, FOR UPDATE ordenado, idempotência na mesma transação) e os números (cobertura e o teste de 50 transferências concorrentes).
- [ ] Criar o CHANGELOG.md com `## v0.1.0` e o rascunho `docs/posts/v0.1.md`.
- [ ] Rodar `uv run pytest --cov=app --cov-fail-under=85`. Esperado: PASS. Conferir também `docker compose up` do zero.
- [ ] Abrir o PR `v0.1 -> main`, esperar o CI verde, fazer o merge e então `git tag -a v0.1.0 -m "v0.1.0" && git push origin v0.1.0`.

---

## Entrega v0.2 (branch `v0.2`): JWT e admin somente leitura

### Tarefa 9: Cadastro, login e JWT

**Files:** criar `app/auth/{router,service,schemas,deps}.py`, `migrations/versions/0002_users.py` e `tests/test_auth.py`; adicionar `JWT_SECRET` ao `.env.example`.

**Interfaces:**
- Produces:
  - `User(id: UUID, email: str unique em minúsculas, password_hash: str, role: "user" | "admin", created_at)`.
  - `register(session, email, password) -> User`, com senha de 8 a 128 caracteres e e-mail repetido dando 409 `email_taken`.
  - `authenticate(session, email, password) -> str`, que devolve o JWT; erro dá 401 `invalid_credentials` com a mesma mensagem para e-mail inexistente e para senha errada.
  - `get_current_user(token) -> User`, que levanta 401 `invalid_token`.
  - Rotas: `POST /auth/register` -> 201 `{"id", "email", "role"}` e `POST /auth/login` -> 200 `{"access_token", "token_type": "bearer", "expires_in": 1800}`.

- [ ] Testes:
  - `test_register_and_login`.
  - `test_duplicate_email_409`, que inclui a mesma letra em maiúsculas.
  - `test_wrong_password_401_same_message_as_unknown_email`.
  - `test_password_stored_hashed`.
  - `test_expired_token_401`, `test_tampered_token_401` e `test_token_of_deleted_user_401`.
- [ ] Falhar, implementar com `pwdlib` (argon2) e PyJWT, passar.
- [ ] Commit `feat: user registration, login and JWT`.

### Tarefa 10: Dono da conta e escopo da idempotência

**Files:** criar `migrations/versions/0003_ownership.py` (adiciona `accounts.owner_id` NOT NULL e `idempotency_records.user_id`, com a PK mudando para `(user_id, key)`); modificar os routers e services de accounts e transfers, `app/idempotency.py` e os testes existentes (as fixtures passam a criar um usuário e um cabeçalho `Authorization`).

**Interfaces:**
- Consumes: `get_current_user`.
- Produces:
  - `run_idempotent(session, user_id: UUID, key, request_hash, action)`.
  - `create_account(session, owner_id)`.
  - `get_account(session, account_id, owner_id)`, que dá `AccountNotFound` se o dono for outro.
  - Em transferências, só a conta de origem precisa ser do usuário; o destino pode ser de qualquer pessoa.
  - Fixture `auth_headers(user) -> dict`.

- [ ] Testes:
  - `test_routes_require_auth_401`, parametrizado sobre todas as rotas de conta e transferência.
  - `test_cannot_read_others_account_404`.
  - `test_cannot_transfer_from_others_account_404`.
  - `test_can_transfer_to_others_account`.
  - `test_same_idempotency_key_different_users_no_conflict`.
- [ ] Falhar, implementar, passar a suíte inteira (os testes da v0.1 adaptados continuam verdes).
- [ ] Commit `feat: account ownership and per-user idempotency`.

### Tarefa 11: Papel de admin (somente leitura)

**Files:** criar `app/admin/{router,service,schemas}.py`, `app/cli.py` e `tests/test_admin.py`.

**Interfaces:**
- Produces:
  - `require_admin(user) -> User`, que dá 403 `forbidden` para quem não é admin. Aqui 403 está certo: a rota existe para todos, o que muda é a permissão.
  - `GET /admin/accounts?limit&before_id`.
  - `GET /admin/transactions?type=&account_id=&from=&to=&limit=&before_id=`, onde `from` e `to` são datas ISO 8601 e o filtro `account_id` casa origem ou destino.
  - `python -m app.cli create-admin --email E`, que lê a senha de `ADMIN_PASSWORD` e promove o usuário se ele já existir.

- [ ] Testes:
  - `test_admin_sees_all_transactions`.
  - `test_admin_filters`, com tipo, conta e período combinados.
  - `test_user_gets_403_on_admin_routes`.
  - `test_admin_has_no_write_routes`: varre `app.routes` e confere que nenhuma rota `/admin/*` aceita POST, PUT, PATCH ou DELETE.
  - `test_register_cannot_set_role`: um `"role": "admin"` no corpo do cadastro é ignorado.
  - `test_cli_create_admin`.
- [ ] Falhar, implementar, passar.
- [ ] Commit `feat: read-only admin role and bootstrap CLI`.

### Tarefa 12: Fechamento da v0.2

- [ ] Atualizar o README (fluxo de auth com curl, papéis e o comando de criar admin), o CHANGELOG `v0.2.0` e `docs/posts/v0.2.md`.
- [ ] Rodar a suíte inteira com cobertura. Esperado: PASS e cobertura de pelo menos 85%.
- [ ] Abrir o PR `v0.2 -> main`, fazer o merge e criar a tag `v0.2.0`.

---

## Entrega v0.3 (branch `v0.3`): Terraform e deploy sob demanda

Nesta entrega o teste de cada tarefa é o `terraform validate`, o `tflint`, um `plan` limpo e, no fim, o smoke test contra o ambiente no ar. Sempre rodar `terraform destroy` ao terminar cada sessão de trabalho.

### Tarefa 13: State remoto e rede

**Files:** criar `infra/bootstrap/main.tf` (bucket S3 com versionamento, criptografia e bloqueio de acesso público), `infra/envs/demo/{backend.tf,main.tf,variables.tf,outputs.tf}` e `infra/modules/network/*`; adicionar o job de Terraform ao `ci.yml` (fmt, validate e tflint).

**Interfaces:**
- Produces:
  - O backend S3 usa `use_lockfile = true` (lock nativo do Terraform 1.10+, sem DynamoDB).
  - Saídas do módulo `network`: `vpc_id`, `public_subnet_ids` e `private_subnet_ids` (2 AZs), mais um NAT Gateway único (para uso sob demanda, sai mais barato que vários VPC endpoints; essa troca vai explicada no README).
  - Todos os recursos levam as tags `Project=digital-wallet` e `Env=demo`.

- [ ] Rodar `terraform -chdir=infra/bootstrap apply` uma vez (esse bucket fica fora do destroy).
- [ ] Rodar `terraform -chdir=infra/envs/demo init && terraform validate && tflint`. Esperado: sem erros.
- [ ] Rodar `plan` e conferir que só aparecem os recursos de rede.
- [ ] Commit `infra: remote state and network module`.

### Tarefa 14: ECR, RDS e segredos

**Files:** criar `infra/modules/ecr/*` e `infra/modules/rds/*`, e modificar `infra/envs/demo/main.tf`.

**Interfaces:**
- Produces:
  - `ecr_repository_url`.
  - RDS PostgreSQL 16 `db.t4g.micro` em sub-rede privada, com `multi_az = var.multi_az` (padrão `false`), `skip_final_snapshot = true` e `deletion_protection = false` (é o que permite o destroy no modelo sob demanda).
  - A senha do banco usa `manage_master_user_password = true` e fica no Secrets Manager, gerenciada pela AWS.
  - O `JWT_SECRET` vem de um `random_password` guardado no Secrets Manager.
  - O security group do RDS só aceita a porta 5432 vinda do SG das tasks do ECS.

- [ ] Rodar validate, tflint e plan. Esperado: limpo e sem segredo em texto plano nas saídas (`sensitive = true`).
- [ ] Commit `infra: ecr, rds and secrets`.

### Tarefa 15: ECS Fargate, ALB, migração e smoke test

**Files:** criar `infra/modules/ecs/*` (cluster, task definition com 0.25 vCPU e 0.5 GB, service com 1 task, ALB HTTP na porta 80, target group com health check em `/health`, log group com retenção de 7 dias e roles de execução e de task com mínimo privilégio), `scripts/migrate.sh` (roda `alembic upgrade head` como `ecs run-task` avulsa) e `scripts/smoke.sh`.

**Interfaces:**
- Produces: as saídas `api_url`, `cluster_name`, `service_name` e `task_definition_family`. O `smoke.sh API_URL` faz cadastro, login, cria duas contas, deposita, transfere e confere o saldo; sai com código diferente de 0 em qualquer falha.

- [ ] `terraform apply`, depois `docker build` e push para o ECR, depois `scripts/migrate.sh` e por fim `scripts/smoke.sh $(terraform output -raw api_url)`. Esperado: o smoke passa.
- [ ] Criar o admin com `ecs run-task` usando override `python -m app.cli create-admin`.
- [ ] Medir o custo por hora com tudo ligado no Cost Explorer e na calculadora da AWS e anotar no README.
- [ ] Rodar `terraform destroy` e conferir no console que nada sobrou além do bucket do state.
- [ ] README: diagrama Mermaid da AWS, o passo a passo de apply e destroy, o custo por hora e as limitações conhecidas (ALB só em HTTP, sem domínio).
- [ ] CHANGELOG `v0.3.0` e `docs/posts/v0.3.md`.
- [ ] Abrir o PR, fazer o merge e criar a tag `v0.3.0`.

---

## Entrega v0.4 (branch `v0.4`): CI/CD e números finais

### Tarefa 16: Deploy e destroy pelo GitHub Actions

**Files:** criar `infra/bootstrap/github_oidc.tf` (provider OIDC e role assumível só pelo repositório, restrita ao environment `demo`), `.github/workflows/deploy.yml` e `.github/workflows/destroy.yml`.

**Interfaces:**
- Produces:
  - `deploy.yml` (`workflow_dispatch`, environment `demo` com aprovação manual): testes, depois build e push da imagem com a tag `${{ github.sha }}`, depois `terraform apply -var image_tag=...`, `migrate.sh` e `smoke.sh`.
  - `destroy.yml` (`workflow_dispatch`, com confirmação digitando `destroy`): roda `terraform destroy`.
  - Nenhuma chave da AWS fica guardada no GitHub, só o ARN da role, em `vars`.

- [ ] Rodar o deploy pelo Actions. Esperado: job verde e smoke passando.
- [ ] Rodar o destroy pelo Actions. Esperado: job verde e console vazio.
- [ ] Commit `ci: oidc deploy and destroy workflows`.

### Tarefa 17: Medição e fechamento

**Files:** criar `scripts/concurrency_check.py` e modificar o README.

**Interfaces:**
- Produces: `concurrency_check.py --url URL --transfers 200 --concurrency 50` (httpx async). Ele cria os usuários e as contas, dispara as transferências mais 20% de repetições com chaves já usadas, e imprime: sucessos, recusas por saldo, repetições devolvidas iguais, saldos negativos (precisa dar 0), divergência entre ledger e saldo (precisa dar 0) e latência p50, p95 e p99.

- [ ] Rodar contra o ambiente no AWS e copiar a saída para o README, na seção "Resultados".
- [ ] Rodar o destroy.
- [ ] Atualizar o CHANGELOG `v0.4.0` e escrever `docs/posts/v0.4.md`.
- [ ] Abrir o PR, fazer o merge e criar a tag `v0.4.0`.

---

## Fora do escopo (agora)

Cognito, HTTPS com domínio próprio, rate limit no login, expiração das chaves de idempotência, bloqueio de conta pelo admin, multimoeda e estorno. Cada um pode virar uma entrega futura.
