# Evidências da segunda entrega

## Validação registrada antes da integração

- [PR #19](https://github.com/GhrCastro/TP01-Computacao-Distribuida/pull/19), commit `8d3f6e98685fccf3c28bb7e84258930271f05ec3`: recuperação de workers, testes, benchmark, reutilização de canais e lotes adaptativos.
- [CI 46998606999](https://github.com/GhrCastro/TP01-Computacao-Distribuida/actions/runs/46998606999): sucesso nos jobs Python 3.11, Python 3.12, Docker Compose e relatório da primeira etapa. O PR registra 20 testes locais aprovados.
- [Medições preliminares](benchmark-entrega2.md): execução em um host, sem atraso artificial; não representam LAN física.

## Validação reproduzível da revisão final

- `python -m pip install -e '.[dev]'` e `python -m pytest -q`.
- `docker compose up --build -d` e `python scripts/verify_compose_entrega1.py` (nome histórico; verifica também recuperação da Entrega 2).
- [Actions](https://github.com/GhrCastro/TP01-Computacao-Distribuida/actions): o workflow da segunda entrega publica resultados pytest, evidências do Compose, PDF SBC de até seis páginas e benchmark JSON com informações do ambiente. A conclusão de cada execução deve ser consultada antes da entrega.
- Falha de worker: reatribuição sem duplicar diagnósticos; todos indisponíveis: falha controlada; queda do líder: nova análise no substituto. Não há migração de jobs nem consenso sob partição.

## Evidências da execução 49191502831

- [GitHub Actions](https://github.com/GhrCastro/TP01-Computacao-Distribuida/actions/runs/49191502831): os jobs de testes em Python 3.11 e 3.12 e de benchmark passaram; os resultados foram registrados em [benchmark-entrega2.md](benchmark-entrega2.md).
- 21 testes automatizados na revisão atual; 3 tamanhos de entrada e 7 repetições por tamanho, com diagnósticos equivalentes.

## Antes de entregar

- Medições do CI 49191502831 já incorporadas ao relatório e ao [benchmark](benchmark-entrega2.md). Conferir a compilação final e preservar os artefatos.
- Grupo: confirmar contribuições individuais e desafios da segunda etapa; revisar o texto-base e gerar o PDF final.
- Apresentação de até oito minutos e submissão no Canvas (PDF, código e instruções). Slides e ensaio ainda pendentes.
