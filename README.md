# AWS Digital Wallet API

API REST de um banco digital simplificado: cria contas, recebe depósitos, transfere valores entre contas e devolve o extrato. O foco está no que um sistema financeiro não pode errar: o saldo nunca fica negativo, mesmo com requisições concorrentes; repetir uma requisição não move dinheiro duas vezes; e todo movimento fica registrado em um extrato que só cresce. Stack: Python 3.12, FastAPI, SQLAlchemy 2.0, Alembic, PostgreSQL 16, uv, Docker Compose e GitHub Actions.

A versão atual (v0.1) roda localmente e ainda não tem autenticação (prevista para a v0.2). O deploy na AWS está no roadmap.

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

- **Routers** (`app/accounts/router.py`, `app/transfers/router.py`): traduzem HTTP, validam a entrada com Pydantic e controlam o commit.
- **Services** (`service.py`): regras de negócio e acesso ao banco, sem dependência do FastAPI.
- **Transversais**: `app/idempotency.py`, `app/errors.py` (exceções de domínio e formato de erro), `app/error_handlers.py` (tradução para HTTP) e `app/logging.py` (logs em JSON com `X-Request-ID`).
- **Esquema**: somente por migrações Alembic (`migrations/`).

## Como rodar

```bash
cp .env.example .env   # depois preencha JWT_SECRET (o comando para gerar está no arquivo)
docker compose up --build
```

O Compose sobe o PostgreSQL, aplica as migrações e inicia a API em `http://localhost:8000`. A documentação interativa fica em `http://localhost:8000/docs`.

Para rodar os testes localmente (requer [uv](https://docs.astral.sh/uv/), Docker e o `.env` criado acima):

```bash
docker compose up -d db
uv sync
uv run pytest
```

## Rotas

| Método | Rota | Descrição |
|--------|------|-----------|
| GET | `/health` | Verifica a API e o banco |
| POST | `/accounts` | Cria uma conta com saldo zero |
| GET | `/accounts/{id}` | Consulta conta e saldo |
| POST | `/accounts/{id}/deposits` | Depósito (exige `Idempotency-Key`) |
| POST | `/transfers` | Transferência entre contas (exige `Idempotency-Key`) |
| GET | `/accounts/{id}/statement?limit=&before_id=` | Extrato, do mais recente ao mais antigo (`limit` de 1 a 100, padrão 20) |

Valores são inteiros em centavos, de 1 a 100.000.000 (R$ 1.000.000,00) por operação.

Criar uma conta (guarde o `id` retornado):

```bash
curl -s -X POST localhost:8000/accounts
```

Depósito de R$ 100,00:

```bash
curl -s -X POST localhost:8000/accounts/<id_origem>/deposits \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: dep-1' \
  -d '{"amount_cents": 10000}'
# 201 {"transaction_id":1,"type":"deposit","amount_cents":10000,"balance_cents":10000}
```

Repetir o mesmo comando devolve a mesma resposta e o saldo continua 10000. A mesma chave com outro corpo devolve 409 `idempotency_key_conflict`. As chaves são globais nesta versão, então use uma nova para cada operação.

Transferência de R$ 25,00:

```bash
curl -s -X POST localhost:8000/transfers \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: tr-1' \
  -d '{"from_account_id": "<id_origem>", "to_account_id": "<id_destino>", "amount_cents": 2500}'
# 201 {"transaction_id":2,"type":"transfer","amount_cents":2500,"from_balance_cents":7500}
```

Extrato:

```bash
curl -s 'localhost:8000/accounts/<id_origem>/statement?limit=10'
```

Para a próxima página, envie em `before_id` o valor de `next_before_id` da resposta.

## Decisões de projeto

- **Centavos inteiros.** Nenhum `float` no caminho do dinheiro; `10.5` e `"100"` são recusados com 422, sem conversão implícita. O banco reforça com `CHECK (balance_cents >= 0)`.
- **`SELECT ... ORDER BY id FOR UPDATE`.** A transferência trava as duas contas sempre na mesma ordem, então transferências cruzadas (A para B e B para A) não entram em deadlock, e o saldo é lido já travado.
- **Idempotência na mesma transação.** O registro da chave e o movimento são gravados juntos ou nenhum dos dois. Um `SAVEPOINT` descarta escritas parciais quando há erro de negócio (por exemplo, saldo insuficiente) e mantém a resposta de erro, que é devolvida na repetição.
- **Ledger append-only.** A aplicação nunca altera nem apaga lançamentos; para cada conta, o saldo é igual à soma dos lançamentos, e os testes verificam isso.
- **Formato único de erro.** `{"error": {"code": "...", "message": "..."}}`, inclusive para rota inexistente e método não permitido. Erros de validação acrescentam `details`.
- **Banco de teste separado.** Os testes criam e usam um banco com sufixo `_test`, sem tocar nos dados de desenvolvimento.

## Resultados

- 45 testes automatizados, 100% de cobertura de `app/` (`uv run pytest --cov=app`). O CI exige no mínimo 85%.
- 50 transferências concorrentes de 100 centavos sobre um saldo de 1000: exatamente 10 concluídas, 40 recusadas com `insufficient_funds`, saldo final 0 (`test_concurrent_transfers_never_negative`).
- 40 transferências cruzadas simultâneas entre duas contas: nenhuma falha e nenhum deadlock (`test_crossed_transfers_no_deadlock`).

Os testes de concorrência usam threads e sessões próprias contra um PostgreSQL real, chamando a camada de serviço com idempotência, sem passar pelo HTTP.

## Roadmap

- **v0.2:** autenticação JWT e administrador somente leitura.
- **v0.3:** infraestrutura na AWS com Terraform, sob demanda.
- **v0.4:** CI/CD e números medidos na AWS.

Mudanças por versão no [CHANGELOG](CHANGELOG.md). Desenho completo em [docs/superpowers/specs](docs/superpowers/specs/2026-12-22-carteira-digital-design.md).
