# API de Carteira Digital na AWS - Design

## Intenção

Projeto de portfólio no GitHub que mostra backend e cloud (AWS) para vagas em bancos e fintechs, aplica o conteúdo da certificação SAA-C03 e serve de alvo para o projeto "Suíte de testes automatizados para aplicação financeira".

## O que a API faz

Um banco digital simplificado: cadastro e login, criação de contas, depósito, transferência entre contas, saldo e extrato.

- O saldo nunca fica negativo.
- A mesma operação nunca é executada duas vezes: toda operação que move dinheiro exige `Idempotency-Key` e roda numa transação do banco.
- O extrato só cresce (ledger append-only) e o saldo bate com a soma do ledger.
- Valores em centavos (inteiro), moeda única BRL.

## Acesso

- JWT emitido pela própria API (sem Cognito).
- Usuário comum só vê e movimenta as próprias contas; o recurso de outro devolve 404.
- O destino de uma transferência pode ser a conta de qualquer usuário.
- Admin: somente leitura. Vê todas as contas e transações, com filtros. Não tem nenhuma rota de escrita.
- O primeiro admin é criado por CLI, nunca pelo cadastro público.

## Infraestrutura

- O ambiente na AWS é sob demanda: `terraform apply` para subir, `terraform destroy` para derrubar.
- VPC com sub-redes públicas e privadas, ALB, ECS Fargate e RDS PostgreSQL privado; segredos no Secrets Manager.
- Deploy pelo GitHub Actions usando OIDC, sem chaves guardadas.

## Entregas

Uma branch por entrega (`v0.1` a `v0.4`), um PR para `main`, uma tag (`v0.1.0` a `v0.4.0`) e um post no LinkedIn.

1. v0.1: API local com Docker, regras de negócio e CI.
2. v0.2: JWT e admin somente leitura.
3. v0.3: Terraform e deploy sob demanda.
4. v0.4: CI/CD do deploy e números finais no README.

## Regras do portfólio (página "Projetos para o GitHub")

- O README traz o que o projeto faz, a arquitetura, como rodar e os resultados em números.
- Uma tag de versão por entrega relevante.
- Testes automatizados rodando no GitHub Actions.
- Um post no LinkedIn por etapa concluída.
- Nenhum segredo ou dado pessoal no código ou no histórico; usar `.env` e `.env.example`.

## Processo

- Agentes que escrevem código usam a skill `ponytail:ponytail`.
- Antes de cada PR, rodar o `ponytail:ponytail-review` e o `ponytail:ponytail-debt`.

## Fora do escopo

Cognito, HTTPS com domínio próprio, rate limit no login, expiração das chaves de idempotência, bloqueio de conta pelo admin, multimoeda e estorno.
