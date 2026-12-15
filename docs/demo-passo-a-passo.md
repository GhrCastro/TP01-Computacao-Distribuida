# Demonstração prática do DebugMesh

Rode os comandos na raiz do clone. Substitua `/caminho/para/o/clone` pelo caminho da sua cópia. A primeira linha que inicia o Docker vale para instalações via Snap.

**Terminal 1:** comandos e resultado. **Terminal 2:** logs ao vivo. Use uma instância de teste, pois a demo para serviços de propósito. Consulte o [dicionário](comandos-demo.md) se tiver dúvida sobre algum comando.

## 1. Demonstração inicial: subir os contêineres

**Terminal 1**

```bash
cd /caminho/para/o/clone
sudo snap start docker.dockerd
python3 -m pip install --target "$HOME/.local/share/debugmesh-entrega2/deps" .
export PYTHONPATH="$HOME/.local/share/debugmesh-entrega2/deps${PYTHONPATH:+:$PYTHONPATH}"
sudo docker compose up --build -d
sudo docker compose ps
```

Dois coordenadores e três workers. Antes da aula, rode tudo uma vez para já ter as imagens e dependências. Repita o export se abrir outro terminal para o cliente.

## 2. Envio do arquivo de log: análise normal

**Terminal 1**

```bash
python3 -m debugmesh submit --coordinator 127.0.0.1:50051 --file samples/ci_pipeline.log --wait
```

Espere ANALYSIS_COMPLETED. Se acabou de subir os serviços, aguarde a eleição do A antes de enviar.

## 3. Visualização dos logs em tempo real

**Terminal 2**

```bash
cd /caminho/para/o/clone
sudo docker compose logs --tail=30 -f coordinator-a coordinator-b worker-a worker-b worker-c
```

Deixe a janela aberta. Ctrl+C fecha só a visualização. O arquivo enviado na etapa anterior é a entrada; estes logs mostram eventos dos serviços.

## 4. Visualização da queda de um worker

**Terminal 1; observe o 2**

```bash
sudo docker compose stop worker-b
sudo docker compose ps -a worker-b
python3 -m debugmesh submit --coordinator 127.0.0.1:50051 --file samples/ci_pipeline.log --wait
```

No Terminal 1, mostre o worker B parado e ANALYSIS_COMPLETED. No Terminal 2, procure task_retry e task_recovered com o mesmo task_id. Aqui o worker é parado antes do segundo envio; você demonstra a recuperação do lote diante de um worker indisponível.

## 5. Bônus: troca de líder

**Terminal 1; observe o 2**

```bash
sudo docker compose start worker-b
sudo docker compose stop coordinator-a
# Aguarde o coordinator-b registrar elected no Terminal 2.
python3 -m debugmesh submit --coordinator 127.0.0.1:50052 --file samples/ci_pipeline.log --wait
```

O B aceita uma nova análise na porta 50052. Não diga que ele recupera a análise antiga: o estado dela ficava com o A.

## 6. Encerrar a demo

**Terminal 1**

```bash
sudo docker compose down
```

Encerre só depois de terminar as demonstrações.

O cenário usa contêineres no mesmo host, não dois computadores físicos. Se o tempo apertar, mostre a execução normal e a falha de worker; a troca de líder é bônus.
