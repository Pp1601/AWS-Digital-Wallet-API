# Changelog

O formato segue o [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e o projeto usa [versionamento semântico](https://semver.org/lang/pt-BR/).

## v0.2.0 - 2026-12-22

### Added

- Cadastro e login com JWT (HS256, 30 minutos) e senhas com argon2.
- Cada conta tem um dono; a conta de outra pessoa responde 404. Idempotência por usuário.
- Administrador somente leitura: `GET /admin/accounts` e `GET /admin/transactions` com filtros.
- CLI `python -m app.cli create-admin`.
- Respostas de erro documentadas no OpenAPI (`/docs`).

### Changed

- **Quebra de compatibilidade:** todas as rotas de conta e transferência exigem `Authorization: Bearer <token>`.
- É preciso recriar o banco local (`docker compose down -v`) e definir `JWT_SECRET` no `.env`.

### Pendências

- As rotas de admin filtram transações sem índice por conta ou data; criar quando a consulta ficar lenta.

## v0.1.0 - 2026-12-22

### Added

- Criação e consulta de contas.
- Depósitos e transferências em centavos, idempotentes pelo cabeçalho `Idempotency-Key`.
- Travamento de linhas em ordem de id: saldo nunca negativo e sem deadlock em transferências cruzadas.
- Extrato paginado sobre um ledger append-only.
- Formato único de erro, inclusive para 404 e 405 do roteamento.
- Logs em JSON com `X-Request-ID`.
- Migrações Alembic e ambiente local com Docker Compose.
- Testes contra PostgreSQL, incluindo concorrência.
- CI no GitHub Actions (ruff, mypy, pytest com cobertura mínima e gitleaks), pre-commit e Dependabot.
