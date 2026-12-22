# Changelog

O formato segue o [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e o projeto usa [versionamento semântico](https://semver.org/lang/pt-BR/).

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
