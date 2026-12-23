# AWS Digital Wallet API

API REST de um banco digital simplificado: cadastra usuários, cria contas, recebe depósitos, transfere valores entre contas e devolve o extrato. O foco está no que um sistema financeiro não pode errar: o saldo nunca fica negativo, mesmo com requisições concorrentes; repetir uma requisição não move dinheiro duas vezes; e todo movimento fica registrado em um extrato que só cresce. Stack: Python 3.12, FastAPI, SQLAlchemy 2.0, Alembic, PostgreSQL 16, uv, Docker Compose e GitHub Actions.

A versão atual (v0.2) roda localmente, com autenticação JWT e um perfil de administrador somente leitura. O deploy na AWS está no roadmap.

## Arquitetura

```mermaid
flowchart LR
    client[Cliente HTTP]
    subgraph compose[Docker Compose]
        subgraph api[FastAPI]
            routers[routers] --> services[services]
        end
        db[(PostgreSQL 16)]
    end
    client -->|":8000"| routers
    services -->|SQLAlchemy| db
```

- **Routers** (`router.py` em `app/auth/`, `app/accounts/`, `app/transfers/` e `app/admin/`): traduzem HTTP, validam a entrada com Pydantic e controlam o commit.
- **Services** (`service.py`): regras de negócio e acesso ao banco, sem dependência do FastAPI.
- **Transversais**: `app/idempotency.py`, `app/errors.py` (exceções de domínio e formato de erro), `app/error_handlers.py` (tradução para HTTP) e `app/logging.py` (logs em JSON com `X-Request-ID`).
- **Esquema**: somente por migrações Alembic (`migrations/`).

## Como rodar

```bash
cp .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(48))"   # copie o valor para JWT_SECRET no .env
docker compose up --build
```

O Compose sobe o PostgreSQL, aplica as migrações e inicia a API em `http://localhost:8000`. A documentação interativa fica em `http://localhost:8000/docs`.

**Vindo da v0.1?** Apague o banco local uma vez com `docker compose down -v` (isso remove todos os dados locais): agora toda conta precisa de um dono, e a migração falha se houver contas antigas.

Para rodar os testes localmente (requer [uv](https://docs.astral.sh/uv/), Docker e o `.env` criado acima):

```bash
docker compose up -d db
uv sync
uv run pytest
```

## Rotas

| Método | Rota | Acesso | Descrição |
|--------|------|--------|-----------|
| GET | `/health` | público | Verifica a API e o banco |
| POST | `/auth/register` | público | Cadastra um usuário (senha de 8 a 128 caracteres) |
| POST | `/auth/login` | público | Devolve o token de acesso |
| POST | `/accounts` | usuário | Cria uma conta com saldo zero |
| GET | `/accounts/{id}` | dono | Consulta conta e saldo |
| POST | `/accounts/{id}/deposits` | dono | Depósito (exige `Idempotency-Key`) |
| POST | `/transfers` | dono da origem | Transferência entre contas (exige `Idempotency-Key`) |
| GET | `/accounts/{id}/statement?limit=&before_id=` | dono | Extrato, do mais recente ao mais antigo (`limit` de 1 a 100, padrão 20) |
| GET | `/admin/accounts?limit=&before_id=` | admin | Lista todas as contas |
| GET | `/admin/transactions` | admin | Lista todas as transações, com filtros |

Valores são inteiros em centavos, de 1 a 100.000.000 (R$ 1.000.000,00) por operação.

## Autenticação e uso

Cadastro e login:

```bash
curl -s -X POST localhost:8000/auth/register \
  -H 'Content-Type: application/json' \
  -d '{"email": "ana@example.com", "password": "uma-senha-segura"}'
# 201 {"id":"...","email":"ana@example.com","role":"user"}

curl -s -X POST localhost:8000/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email": "ana@example.com", "password": "uma-senha-segura"}'
# 200 {"access_token":"...","token_type":"bearer","expires_in":1800}

TOKEN=<access_token>
```

Criar uma conta (guarde o `id` retornado):

```bash
curl -s -X POST localhost:8000/accounts -H "Authorization: Bearer $TOKEN"
```

Depósito de R$ 100,00:

```bash
curl -s -X POST localhost:8000/accounts/<id_origem>/deposits \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: dep-1' \
  -d '{"amount_cents": 10000}'
# 201 {"transaction_id":1,"type":"deposit","amount_cents":10000,"balance_cents":10000}
```

Repetir o mesmo comando devolve a mesma resposta e o saldo continua 10000. A mesma chave com outro corpo devolve 409 `idempotency_key_conflict`. As chaves valem por usuário: use uma nova para cada operação sua.

Transferência de R$ 25,00 (o destino pode ser a conta de qualquer usuário):

```bash
curl -s -X POST localhost:8000/transfers \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: tr-1' \
  -d '{"from_account_id": "<id_origem>", "to_account_id": "<id_destino>", "amount_cents": 2500}'
# 201 {"transaction_id":2,"type":"transfer","amount_cents":2500,"from_balance_cents":7500}
```

Extrato:

```bash
curl -s 'localhost:8000/accounts/<id_origem>/statement?limit=10' -H "Authorization: Bearer $TOKEN"
```

Para a próxima página, envie em `before_id` o valor de `next_before_id` da resposta.

## Papéis

- **user:** vê e movimenta apenas as próprias contas (a conta de outra pessoa responde 404), mas pode transferir **para** a conta de qualquer pessoa.
- **admin:** nas rotas `/admin`, somente leitura. `GET /admin/transactions` aceita os filtros `type` (`deposit` ou `transfer`), `account_id` (origem ou destino), `from` (inclusivo), `to` (exclusivo: `to=2026-01-04` deixa de fora o dia 4 inteiro), `limit` e `before_id`. Datas sem fuso são lidas como UTC.

O cadastro público só cria usuários comuns. O primeiro admin é criado por linha de comando:

Primeiro leia a senha (digite-a e tecle Enter; ela não fica no histórico do shell):

```bash
read -rs ADMIN_PASSWORD && export ADMIN_PASSWORD
```

Depois rode um dos comandos:

```bash
uv run python -m app.cli create-admin --email admin@example.com

# ou dentro do container da API
docker compose exec -e ADMIN_PASSWORD api python -m app.cli create-admin --email admin@example.com
```

Se o e-mail já estiver cadastrado, o comando promove o usuário existente e mantém a senha dele. **Se aparecer `promoted` para um e-mail que você esperava ser novo, alguém o cadastrou antes: trate como incidente e não use essa conta.** Ela já está como admin, com a senha de quem a cadastrou; rebaixe-a direto no banco (apagar o usuário falha se ele já tiver contas):

```bash
docker compose exec db psql -U wallet -d wallet -c "UPDATE users SET role='user' WHERE email='admin@example.com'"
```

```bash
curl -s 'localhost:8000/admin/transactions?type=transfer&from=2026-01-01&to=2026-02-01' \
  -H "Authorization: Bearer $ADMIN_TOKEN"   # token do login do admin
```

## Decisões de projeto

- **Centavos inteiros.** Nenhum `float` no caminho do dinheiro; `10.5` e `"100"` são recusados com 422, sem conversão implícita. O banco reforça com `CHECK (balance_cents >= 0)`.
- **`SELECT ... ORDER BY id FOR UPDATE`.** A transferência trava as duas contas sempre na mesma ordem, então transferências cruzadas (A para B e B para A) não entram em deadlock, e o saldo é lido já travado.
- **Idempotência na mesma transação.** O registro da chave e o movimento são gravados juntos ou nenhum dos dois. Um `SAVEPOINT` descarta escritas parciais quando há erro de negócio (por exemplo, saldo insuficiente) e mantém a resposta de erro, que é devolvida na repetição.
- **Ledger append-only.** A aplicação nunca altera nem apaga lançamentos; para cada conta, o saldo é igual à soma dos lançamentos, e os testes verificam isso.
- **JWT HS256 com validade de 30 minutos.** O papel é lido do banco a cada requisição, não do token, então rebaixar um admin vale na hora.
- **Senhas com argon2.** O login responde igual para senha errada e e-mail inexistente.
- **401, 403 e 404.** Sem token válido: 401. Usuário comum em rota de admin: 403. Conta de outra pessoa: 404 (`account_not_found`), para não revelar que ela existe.
- **Idempotência por usuário.** Dois usuários podem usar a mesma chave sem conflito.
- **Formato único de erro.** `{"error": {"code": "...", "message": "..."}}`, inclusive para rota inexistente e método não permitido. Erros de validação acrescentam `details`. O `/docs` mostra esse formato nas respostas de erro.
- **Banco de teste separado.** Os testes criam e usam um banco com sufixo `_test`, sem tocar nos dados de desenvolvimento.

## Resultados

- 100 testes automatizados, 99% de cobertura de `app/` (`uv run pytest --cov=app`). O CI exige no mínimo 85%.
- 50 transferências concorrentes de 100 centavos sobre um saldo de 1000: exatamente 10 concluídas, 40 recusadas com `insufficient_funds`, saldo final 0 (`test_concurrent_transfers_never_negative`).
- 40 transferências cruzadas simultâneas entre duas contas: nenhuma falha e nenhum deadlock (`test_crossed_transfers_no_deadlock`).

Os testes de concorrência usam threads e sessões próprias contra um PostgreSQL real, chamando a camada de serviço com idempotência, sem passar pelo HTTP.

## Roadmap

- ~~**v0.2:** autenticação JWT e administrador somente leitura.~~ Concluída.
- **v0.3:** infraestrutura na AWS com Terraform, sob demanda.
- **v0.4:** CI/CD e números medidos na AWS.

Mudanças por versão no [CHANGELOG](CHANGELOG.md).
