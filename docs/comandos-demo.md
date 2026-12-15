# Dicionário de comandos do DebugMesh

Para o fluxo completo, veja o [passo a passo](demo-passo-a-passo.md).

| Comando ou opção | Para que serve |
| --- | --- |
| `sudo snap start docker.dockerd` | Liga o serviço Docker instalado via Snap no WSL. Só para quem usa Docker via Snap. |
| `python3 -m pip install --target … .` | Instala a CLI e as dependências em uma pasta separada, sem mexer no Python do sistema. |
| `export PYTHONPATH=…` | Faz o Python encontrar a instalação nesse terminal. |
| `sudo docker compose up --build -d` | Constrói as imagens e sobe dois coordenadores e três workers em segundo plano. |
| `sudo docker compose ps` / `ps -a worker-b` | Mostra o estado dos serviços; com `-a`, inclui o worker parado. |
| `python3 -m debugmesh submit --coordinator … --file … --wait` | Envia um arquivo e aguarda o resultado. Porta 50051: A; porta 50052: B. |
| `sudo docker compose logs --tail=30 -f …` | Mostra eventos recentes e continua acompanhando em tempo real. Ctrl+C não derruba serviços. |
| `sudo docker compose stop worker-b` / `start worker-b` | Simula a indisponibilidade de um worker / restaura o worker. |
| `sudo docker compose stop coordinator-a` | Simula a queda do líder. Aguarde o B registrar `elected` antes de usar a porta 50052. |
| `sudo docker compose down` | Encerra os serviços da demo. |

O arquivo `samples/ci_pipeline.log` é a entrada da análise. As mensagens de `compose logs` são os eventos dos próprios serviços.
