# DebugMesh | segunda entrega

## Executar localmente

Requisitos: Python 3.10+, Docker Engine e Compose v2 para o cenário com contêineres. Em Windows, use WSL ou Docker Desktop.

```sh
python -m pip install -e '.[dev]'
python -m pytest -q
docker compose up --build -d
python -m debugmesh submit --coordinator 127.0.0.1:50051 --file samples/ci_pipeline.log --wait
```

O líder de maior prioridade é normalmente o coordenador A. Aguarde a eleição antes de submeter. Execute o roteiro automatizado abaixo em uma instância de teste: ele para e reinicia serviços para demonstrar falhas. Não o rode em uma instância compartilhada que esteja processando trabalhos de outras pessoas.

```sh
python scripts/verify_compose_entrega1.py
docker compose logs --no-color coordinator-a coordinator-b
docker compose down
```

Para iniciar os processos diretamente, siga o [guia de rede](teste-multimaquinas-entrega1.md), usando a revisão da segunda entrega em todos os hosts e não a branch histórica do guia. Para teste real em duas máquinas, use endereços LAN distintos e mantenha o gRPC em rede confiável.

## Falhas tratadas

- Para cada lote, o coordenador faz até três **tentativas totais** por padrão. Em erros transitórios (`UNAVAILABLE`, `DEADLINE_EXCEEDED`, `RESOURCE_EXHAUSTED`), tenta o próximo worker em rotação. `--max-task-attempts` ajusta o limite e `--worker-timeout` ajusta o prazo de cada RPC.
- O mesmo ID de tarefa acompanha todas as tentativas. O serviço do worker apenas calcula diagnósticos, sem efeitos externos. O coordenador agrega só a primeira resposta bem-sucedida; o trabalho iniciado num worker que estourou o prazo pode continuar nele sem duplicar o resultado agregado.
- Ao esgotar as tentativas, a análise termina como `ANALYSIS_FAILED`. Os logs de recuperação usam `task_retry`, `task_recovered` e `task_exhausted`.
- Se o líder cair, o substituto pode atender **novas análises**. As antigas não são migradas: o estado é mantido em memória e não há replicação nem recuperação de jobs do líder anterior. A eleição da Entrega 1 não é consenso e não garante segurança sob partição.

## Benchmark e demonstração

O requisito adicional escolhido é a [análise de desempenho](benchmark-entrega2.md). O teste rápido no mesmo host valida o fluxo; para o relatório, registrem a topologia realmente usada e coletem as amostras do cenário da apresentação. Os atrasos artificiais dos workers no Compose ilustram paralelismo numa demo. Removam-nos para medir desempenho e anotem as condições de execução.

Roteiro sugerido (até 8 minutos):

1. 1,5 min: problema, coordenadores, eleição, workers, lotes e fluxo gRPC.
2. 2 min: execução normal; depois desligar um worker e mostrar o mesmo lote reatribuído no log.
3. 1,5 min: parar todos os workers para mostrar falha controlada; restaurá-los e demonstrar uma análise nova após troca de líder.
4. 2 min: mostrar comparação sequencial/distribuída, verificar resultados equivalentes e explicar o custo da comunicação.
5. 1 min: limitações e participação do grupo.

O [relatório SBC](relatorio-entrega2.tex) preserva o texto-base do grupo e incorpora os dados preliminares já registrados. A equipe deve revisar e complementar contribuições e resultados antes da submissão. O CI publica o PDF e os resultados do benchmark como artefatos. Não declare execução em dois hosts se só foram utilizados contêineres.
