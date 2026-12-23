# NeuroTech Platform — v0.1 (LED virtual)

Captura EEG do NeuroSky → ingestão e armazenamento → processamento → decisão segura → site que muda de cor.

> **Importante:** as cores representam **padrões relativos de bandas de frequência** (alpha × beta)
> comparados à sua própria calibração. São uma escolha artística. **EEG de um canal não detecta emoções.**

```text
NeuroSky ──BT──► acquisition-agent ──► Redis Streams ──► ingestion ──► PostgreSQL
 (headset)        (no seu PC)          (Docker)     └──► processing ──► decision-engine ──► web-gateway ──► navegador
```

| Serviço | Onde roda | Responsabilidade |
|---|---|---|
| `acquisition-agent` | **no seu PC** (fora do Docker) | Bluetooth, protocolo ThinkGear, reconexão, buffer local |
| `redis` | Docker | Broker: filas duráveis entre os serviços |
| `postgres` | Docker | Banco: dado bruto preservado + features + comandos |
| `ingestion` | Docker | Valida, deduplica, grava em lote (at-least-once + idempotência) |
| `processing` | Docker | Filtros, janelas de 2 s, band power, qualidade do sinal |
| `decision-engine` | Docker | Calibração, histerese, limite de taxa, timeout → comando |
| `web-gateway` | Docker | Envia comandos ao site via WebSocket (o "LED virtual") |

Por que o agente fica fora do Docker? O Docker Desktop (Windows/Mac) **não acessa o Bluetooth**.
Rodar o código de hardware fora do cluster e publicar num broker é o padrão "edge agent" de IoT.

---

## 1. Docker em 2 minutos

- **Imagem**: a receita pronta (Python + dependências + código), gerada por um `Dockerfile`.
- **Container**: uma imagem rodando. É descartável, então nada importante fica dentro dele.
- **Volume**: onde os dados sobrevivem (`pg-data`, `redis-data`). `docker compose down` mantém os volumes.
- **Rede**: dentro do compose, os serviços se acham pelo nome (`redis:6379`, `postgres:5432`).
- **Compose**: o `docker-compose.yml` descreve tudo; `docker compose up` sobe tudo.

Comandos que você vai usar:

```bash
docker compose up -d --build        # constrói as imagens e sobe em segundo plano
docker compose ps                   # status + health de cada serviço
docker compose logs -f processing   # acompanha os logs de um serviço
docker compose restart ingestion    # reinicia um serviço
docker compose stop postgres        # derruba só o banco (teste de resiliência!)
docker compose down                 # para tudo (dados ficam nos volumes)
docker compose down -v              # para tudo E APAGA os dados
```

---

## 2. Pré-requisitos

1. **Docker Desktop**: https://www.docker.com/products/docker-desktop (no Windows, aceite o WSL 2).
2. **Python 3.11+**: https://www.python.org/downloads (no Windows marque *Add python.exe to PATH*).
3. **VS Code** com a extensão *Python* (e opcionalmente *Docker*).

---

## 3. Primeiro teste: tudo simulado (sem headset)

Na pasta `neurotech-platform`, pelo terminal do VS Code:

```bash
# Windows (PowerShell): copy .env.example .env
cp .env.example .env
# edite o .env e troque POSTGRES_PASSWORD

docker compose --profile sim up -d --build
docker compose ps        # espere tudo ficar "healthy" (~30 s)
```

Abra **http://localhost:8000**. O LED fica branco por ~20 s (**calibração**) e depois alterna entre
violeta (perto da linha de base), azul (alpha predominante) e laranja (beta predominante).
A cada 45 s o simulador "solta o sensor" e o LED fica **cinza** (sinal insuficiente).

Swagger do gateway: http://localhost:8000/docs · Health: http://localhost:8000/health

Quando terminar: `docker compose --profile sim down`

---

## 4. Com o NeuroSky real

### 4.1 Parear o headset
- **Windows**: Configurações → Bluetooth → Adicionar dispositivo → *MindWave Mobile* (PIN `0000` se pedir).
  Depois: *Mais opções de Bluetooth* → aba **Portas COM** → anote a porta de **Saída** (ex.: `COM5`).
- **Linux**: `bluetoothctl` → `scan on` → `pair <MAC>` → `trust <MAC>`; depois `sudo rfcomm bind 0 <MAC>` → `/dev/rfcomm0`.
- **Mac**: pareie nas Preferências; a porta aparece em `ls /dev/tty.*`.

### 4.2 Subir a plataforma (sem o simulador)
```bash
docker compose up -d --build
```

### 4.3 Rodar o agente de aquisição no seu PC
```bash
cd services/acquisition-agent
python -m venv .venv
# Windows: .venv\Scripts\activate      | Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env                # Linux/Mac: cp .env.example .env
```
No `services/acquisition-agent/.env`, ajuste:
```ini
ACQ_SOURCE=serial
SERIAL_PORT=COM5
```
E rode:
```bash
python -m app.main
```
Você verá logs JSON como `"dispositivo conectado"` e, a cada 10 s, `"status"` com `packets_ok`.
Desligue o headset: o agente registra a queda e reconecta sozinho (backoff 1 s → 2 s → … → 30 s).
`Ctrl+C` encerra e esvazia o buffer.

**Dica de qualidade:** sensor da testa firme na pele, clipe na orelha, cabelo fora do caminho.
Fique parada durante a calibração (primeiros ~20 s). Mexer, piscar forte e apertar os dentes viram
artefatos, e o sistema deve mostrá-los como "sinal insuficiente", não como mudança de estado.

---

## 5. Como validar cada parte

### Mensagens chegando no Redis
```bash
docker compose exec redis redis-cli XLEN eeg.raw.v1          # cresce ~8/s
docker compose exec redis redis-cli XINFO GROUPS eeg.raw.v1  # "lag" e "pending" devem ficar ~0
```

### Dados no PostgreSQL
```bash
docker compose exec postgres psql -U neuro -d neurotech
```
```sql
-- volume por tabela
SELECT (SELECT count(*) FROM raw_eeg_chunks) raw, (SELECT count(*) FROM device_metrics) metrics,
       (SELECT count(*) FROM eeg_features) features, (SELECT count(*) FROM device_commands) commands;

-- continuidade: 0 = nenhum chunk perdido entre o agente e o banco
SELECT session_id, max(seq) + 1 - count(*) AS chunks_perdidos FROM raw_eeg_chunks GROUP BY session_id;

-- reconexões por sessão
SELECT session_id, count(DISTINCT connection_id) AS conexoes FROM raw_eeg_chunks GROUP BY session_id;

-- qualidade ao longo do tempo
SELECT date_trunc('minute', window_end_at) m, round(avg(quality_score)::numeric, 2) q,
       sum((NOT quality_usable)::int) janelas_ruins
FROM eeg_features GROUP BY 1 ORDER BY 1 DESC LIMIT 10;

-- estados emitidos
SELECT state, count(*) FROM device_commands GROUP BY state;
```

### Teste de resiliência (faça!)
```bash
docker compose stop postgres     # espere 20 s: o site continua funcionando
docker compose start postgres    # a ingestão grava o atraso acumulado
```
Rode de novo a query de `chunks_perdidos`: deve continuar **0**.

### Testes unitários
```bash
cd services/acquisition-agent && pip install -r requirements.txt && python -m pytest -q
cd services/processing       && pip install -r requirements.txt && python -m pytest -q
cd services/decision-engine  && pip install -r requirements.txt && python -m pytest -q
```

---

## 6. Garantias (e o que NÃO é garantido)

- **At-least-once**: o consumidor só confirma (ACK) depois de gravar. Se cair, a mensagem volta.
- **Sem duplicatas no banco**: `UNIQUE (session_id, seq)` + `ON CONFLICT DO NOTHING`.
- **Perda detectável**: lacunas em `seq` / `first_sample_index` aparecem nas queries e nos logs.
- **Buffer local** no agente (~40 min) se o Redis cair. Se encher, descarta os mais antigos **e conta**.
- **Não há exactly-once** de ponta a ponta, e não fingimos que há.
- **Estado seguro**: sem features por 3 s → `sem_dados`; sem comandos dentro do TTL → o próprio site
  apaga o LED. Cada camada tem seu watchdog independente (o ESP32 também terá o dele).

---

## 7. Estrutura

```text
neurotech-platform/
├── docker-compose.yml        # orquestração
├── .env.example              # variáveis da plataforma (copie para .env)
├── docs/contracts.md         # contratos de eventos versionados
└── services/
    ├── acquisition-agent/    # roda no host; .env próprio
    │   ├── app/  (config, thinkgear, transports, publisher, main)
    │   └── tests/
    ├── ingestion/            # app/ (schemas, models, main)
    ├── processing/           # app/ (dsp, quality, main) + tests/
    ├── decision-engine/      # app/ (engine, main) + tests/
    └── web-gateway/          # app/main.py + static/index.html
```

Cada serviço tem seu `requirements.txt`, `Dockerfile` e config própria. **Não existe biblioteca
compartilhada**: o que os une são os contratos em `docs/contracts.md`. Os módulos pequenos repetidos
(ex.: `logging_setup.py`) são duplicação intencional para manter os serviços independentes.

## 8. Próximos passos planejados
- Alembic no lugar do `create_all` (migrations versionadas).
- TimescaleDB se o volume de dados brutos crescer.
- Protocolo de calibração com tarefas rotuladas (olhos fechados × tarefa mental) → base para ML.
- `mqtt-gateway` + Mosquitto + ESP32 (LEDs da jaqueta), consumindo o mesmo `device.command.v1`.
