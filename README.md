# neuroled-Brain-Controlled-Light-Stick-Using-EEG-Signals V0 

## Sobre o Neuroled

**Uma interface cérebro-computador (BCI) acessível, que muda a cor de uma luz a partir dos sinais elétricos do cérebro.**

Um headset com um único sensor capta sinais de eletroencefalografia (EEG). Uma plataforma de software processa o sinal em tempo real, compara com o padrão de sinais elétricos da própria pessoa e acende um bastão de luz virtual no navegador (aqui simulamos com um lightstick chamado ARMY Bomb, mas pode ser qualquer outra fonte de luz).

> **Importante:** as cores representam padrões relativos de frequência (alpha × beta) e são uma escolha aleatória. **EEG de um canal não detecta emoções nem lê pensamentos.** Este projeto é experimental e educacional, não um dispositivo médico.

**Quer só ver funcionando?** Vá direto para [Como rodar](#como-rodar). Há um simulador, então o headset não é necessário.

## Sumário

- [Contexto](#contexto)
- [Objetivo e propósito](#objetivo-e-propósito)
- [O que há de inovador](#o-que-há-de-inovador)
- [Como funciona](#como-funciona)
- [Arquitetura](#arquitetura)
- [Ferramentas utilizadas](#ferramentas-utilizadas)
- [Como rodar](#como-rodar)
- [Como validar](#como-validar)
- [Desafios e limitações](#desafios-e-limitações)
- [Próximos passos](#próximos-passos)
- [Estrutura do repositório](#estrutura-do-repositório)

---

## Contexto

### O que é uma BCI?

Uma **interface cérebro-computador** mede a atividade do cérebro e a transforma em comandos para uma máquina, sem passar pelos músculos. Ela pode ser invasiva, com implantes, ou não invasiva, como o **EEG**, que mede a atividade elétrica por eletrodos sobre a pele.

O caminho tradicional costuma ficar restrito a laboratórios e clínicas. O neuroled explora uma alternativa:

| | BCI de laboratório ou clínica | neuroled |
|---|---|---|
| **Sensores** | Dezenas a centenas de eletrodos, ou implantes | 1 eletrodo seco na testa |
| **Preparo** | Gel condutor e montagem demorada | Colocar o headset, sem gel |
| **Equipamento** | Caro, com operação especializada | NeuroSky MindWave Mobile 2 (referência: ~US$ 130), Bluetooth e uma pilha AAA |

Essa simplicidade tem um custo: um único canal fornece muito menos informação. Por isso, o projeto trata a qualidade do sinal como parte central da solução.

### O que são dados de EEG?

São uma sequência de números. Cada um é a tensão medida em um instante, e o MindWave gera **512 por segundo**. O sinal tem apenas alguns microvolts e se mistura facilmente ao ruído dos olhos e dos músculos.

A informação está no **ritmo**. Ao converter a onda em frequências, vemos quanto de cada banda está presente:

| Banda | Faixa | Associação comum | Usada na decisão? |
|---|---|---|:---:|
| Delta | 1–4 Hz | Sono profundo; em vigília, costuma indicar movimento | — |
| Theta | 4–8 Hz | Sonolência, devaneio, memória | — |
| **Alpha** | 8–13 Hz | Repouso relaxado, mais forte de olhos fechados | ✅ |
| **Beta** | 13–30 Hz | Atenção ativa, esforço mental | ✅ |
| Gamma | 30–45 Hz | Processamento rápido; na testa, muito contaminada por músculos | — |

Essas associações são tendências gerais, não um diagnóstico do que a pessoa sente ou pensa.

---

## Objetivo e propósito

**A pergunta que move o projeto:** é possível construir uma BCI de ponta a ponta, do sensor à luz, com um headset de um único sensor e ferramentas acessíveis?

**Objetivos desta versão:**

1. Captar EEG real com um headset de consumo.
2. Processar o sinal em tempo real e avaliar sua qualidade.
3. Transformar o resultado em um comando seguro e visível.
4. Preservar os dados brutos para estudo, reprocessamento e, no futuro, IA (já em andamento, principalmente para calibrar e remover ruídos do sistema de captação).

**Para quem isso importa:** a luz é o primeiro passo. O mesmo fluxo de sinal, processamento, decisão e comando é a base de tecnologias assistivas para **pessoas com deficiência motora**:

- **Comunicação:** soletradores por EEG para quem não fala nem se move, como em casos avançados de ELA.
- **Mobilidade:** poucos comandos confiáveis para guiar uma cadeira de rodas assistida.
- **Próteses e reabilitação:** a imaginação do movimento para acionar órteses e apoiar a reabilitação após um AVC.
- **Casa conectada:** luzes, TV e pedido de ajuda.

Essas aplicações são a **visão de longo prazo**, não recursos atuais. Elas exigiriam mais canais, validação clínica e requisitos de segurança próprios.

---

## O que há de inovador

A inovação não está em inventar um sensor, mas em combinar **hardware acessível, engenharia de dados e honestidade sobre o sinal**:

- **Acessível de ponta a ponta:** um headset de consumo e um computador bastam. O simulador permite estudar o projeto até sem o headset.
- **Cada pessoa é sua própria referência:** o sistema se calibra no início da sessão e compara a pessoa com ela mesma, não com uma média genérica.
- **Prefere dizer "não sei":** quando o sinal é avaliado como ruim, a luz fica cinza em vez de inventar um estado.
- **Processamento transparente:** as bandas são recalculadas a partir da onda bruta, com filtros configuráveis. Os índices proprietários do headset (*Attention* e *Meditation*) são gravados, mas não participam da decisão.
- **Decisões auditáveis:** cada comando registra o motivo, os valores usados e a versão das regras.
- **Pronto para evoluir:** a luz é só um consumidor do comando. Outro atuador pode usar o mesmo contrato, e o formato dos dados já prevê headsets multicanais.
- **Tecnologia com identidade:** o resultado aparece em um objeto da cultura pop, a ARMY Bomb, o que torna a neurotecnologia mais próxima e visual como um wearable (a ideia surgiu no meio de um show musical).

---

## Como funciona

```mermaid
flowchart LR
    A["1. Cérebro<br/>atividade elétrica"] --> B["2. Sensor<br/>512 amostras/s"]
    B --> C["3. Processamento<br/>filtros e bandas"]
    C --> D["4. Decisão<br/>compara com a linha de base"]
    D --> E["5. Atuador<br/>a luz muda de cor"]
```

1. **Cérebro:** milhões de neurônios disparando juntos geram pequenas correntes elétricas.
2. **Sensor:** o eletrodo na testa (posição FP1) mede a tensão em relação ao clipe na orelha. O chip ThinkGear amplifica, filtra, digitaliza e envia o sinal por Bluetooth.
3. **Processamento:** a cada 0,5 s, o sistema analisa os últimos 2 s de sinal. Ele remove a interferência da rede elétrica (60 Hz), mantém a faixa de 1 a 45 Hz, calcula a potência de cada banda e dá uma nota de qualidade.
4. **Decisão:** o índice `alpha / (alpha + beta)` é suavizado e comparado à linha de base, formada por 40 janelas boas (cerca de 20 s). Um novo estado só vale depois de se repetir por 3 janelas, o que evita que a luz fique piscando.
5. **Atuador:** o comando chega ao navegador por WebSocket e muda a cor da luz.

### O que cada cor significa

| Cor | Estado | Significado |
|---|---|---|
| ⚪ Branco | `calibrando` | Aprendendo a linha de base da pessoa |
| 🟣 Violeta | `neutro` | Próximo da linha de base |
| 🔵 Azul | `alpha_predominante` | Mais alpha que o habitual da pessoa |
| 🟠 Laranja | `beta_predominante` | Mais beta que o habitual da pessoa |
| 🔘 Cinza | `sinal_insuficiente` | Sinal ruim: o sistema não arrisca um estado |
| ⚫ Quase apagado | `sem_dados` | Nenhum dado recebido há mais de 3 s |

<details>
<summary><b>O que o MindWave envia</b></summary>

Cada pacote ThinkGear segue o formato `0xAA 0xAA | tamanho | dados | checksum`.

| Código | Campo | Frequência | Uso no projeto |
|---|---|---|---|
| `0x80` | Onda bruta (inteiro de 16 bits) | 512 por segundo | Base de todo o processamento |
| `0x02` | *Poor signal* (0 = bom, 200 = sensor solto) | 1 por segundo | Entra na nota de qualidade |
| `0x83` | 8 bandas calculadas pelo chip | 1 por segundo | Gravadas para comparação |
| `0x04` / `0x05` | *Attention* / *Meditation* (0–100) | 1 por segundo | Gravados, não usados: algoritmo fechado |
| `0x16` | Força da piscada | Quando ocorre | Candidata a comando futuro |

</details>

---

## Arquitetura

```mermaid
flowchart LR
    H["MindWave<br/>headset"] -->|Bluetooth| AG["acquisition-agent<br/>no seu PC"]
    AG --> R[("Redis Streams")]
    subgraph DC["Docker Compose"]
        R <--> P["processing"]
        R <--> D["decision-engine"]
        R --> I["ingestion"]
        I --> PG[("PostgreSQL")]
        R --> W["web-gateway"]
    end
    W -->|WebSocket| N["LED virtual<br/>no navegador"]
```

Os serviços não se chamam diretamente: todos trocam eventos pelo Redis Streams.

| Serviço | Onde roda | Responsabilidade |
|---|---|---|
| `acquisition-agent` | **No seu PC** | Bluetooth, protocolo ThinkGear, reconexão e buffer local |
| `redis` | Docker | Filas duráveis entre os serviços |
| `processing` | Docker | Filtros, janelas de 2 s, potência das bandas e qualidade |
| `decision-engine` | Docker | Calibração, histerese, limite de taxa e timeout |
| `web-gateway` | Docker | Site e envio dos comandos por WebSocket |
| `ingestion` | Docker | Validação, deduplicação e gravação em lote |
| `postgres` | Docker | Dados brutos, features e comandos |

**Por que o agente fica fora do Docker?** O Docker Desktop (Windows/Mac) não acessa o Bluetooth. Rodar o código de hardware no computador e publicar em um broker é o padrão *edge agent*, comum em IoT.

Os formatos dos eventos são versionados e estão em [`docs/contracts.md`](docs/contracts.md).

### Garantias

- **Entrega *at-least-once* na gravação:** a ingestão só confirma uma mensagem depois de salvá-la no banco.
- **Sem duplicatas no banco:** chaves únicas descartam mensagens reenviadas.
- **Perda detectável:** lacunas na numeração aparecem nas consultas e nos logs.
- **Buffer local:** o agente guarda cerca de 40 min de dados em memória se o Redis cair. Se encher, descarta os mais antigos e conta quantos.
- **Estado seguro:** sem dados por 3 s, a decisão passa para `sem_dados`. Se os comandos pararem de chegar, o próprio site apaga a luz.
- **O que não é garantido:** não há entrega *exactly-once* de ponta a ponta.

---

## Ferramentas utilizadas

| Área | Ferramenta | Para quê |
|---|---|---|
| **Hardware** | NeuroSky MindWave Mobile 2 | Captação do EEG |
| **Linguagem** | Python (3.12 nos containers) | Todos os serviços |
| **Aquisição** | pyserial | Leitura do headset pela porta serial Bluetooth |
| **Sinais** | NumPy, SciPy | Filtros, espectro (Welch) e potência das bandas |
| **Mensageria** | Redis Streams | Comunicação em tempo real entre serviços |
| **Dados** | PostgreSQL 16, SQLAlchemy 2 | Armazenamento e auditoria |
| **Validação** | Pydantic | Contratos dos eventos e configuração |
| **Web** | FastAPI, Uvicorn, WebSocket | Servidor e comunicação com o navegador |
| **Interface** | HTML, CSS, JavaScript e SVG | LED virtual e painel, sem framework |
| **Infraestrutura** | Docker, Docker Compose | Subir toda a plataforma com um comando |
| **Testes** | pytest | Protocolo, processamento e decisão |

---

## Como rodar

### 1. Pré-requisitos

- [Docker Desktop](https://www.docker.com/products/docker-desktop) (no Windows, aceite o WSL 2)
- [Python 3.11+](https://www.python.org/downloads), necessário para usar o headset real ou rodar os testes. No Windows, marque *Add python.exe to PATH*.

### 2. Configure o ambiente

Na raiz do repositório, crie um arquivo chamado `.env`:

```ini
POSTGRES_DB=neurotech
POSTGRES_USER=neuro
POSTGRES_PASSWORD=troque-esta-senha
```

Use só letras, números e hífens na senha, porque ela entra em uma URL de conexão.

### 3. Opção A: com o simulador (sem headset)

```bash
docker compose --profile sim up -d --build
docker compose ps        # espere todos os serviços ficarem "healthy"
```

Abra **http://localhost:8000**. A luz fica branca por cerca de 20 s, durante a calibração, e depois alterna entre violeta, azul e laranja. A cada 45 s, o simulador "solta o sensor" e ela fica cinza.

Para encerrar:

```bash
docker compose --profile sim down
```

### 4. Opção B: com o MindWave

**Pareie o headset:**

- **Windows:** Configurações → Bluetooth → Adicionar dispositivo → *MindWave Mobile* (PIN `0000`, se pedir). Em *Mais opções de Bluetooth* → **Portas COM**, anote a porta de **Saída** (ex.: `COM5`).
- **Linux:** `bluetoothctl` → `scan on` → `pair <MAC>` → `trust <MAC>`. Depois, `sudo rfcomm bind 0 <MAC>` cria `/dev/rfcomm0`.
- **Mac:** pareie nos ajustes de Bluetooth. A porta aparece em `ls /dev/tty.*`.

**Suba a plataforma, sem o simulador:**

```bash
docker compose up -d --build
```

**Prepare o agente:**

```bash
cd services/acquisition-agent
python -m venv .venv
# Windows:   .venv\Scripts\activate
# Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
```

Crie um arquivo `.env` **dentro de `services/acquisition-agent`**, com a sua porta:

```ini
ACQ_SOURCE=serial
SERIAL_PORT=COM5
```

**Inicie a captura** e abra http://localhost:8000:

```bash
python -m app.main
```

O log deve mostrar `"dispositivo conectado"`. Se o headset desligar, o agente tenta reconectar sozinho. `Ctrl+C` encerra a captura.

> **Para um sinal melhor:** encoste bem o sensor na testa, prenda o clipe na orelha e afaste o cabelo. Durante a calibração, fique parado(a), sem apertar os dentes nem piscar com força.

### Comandos úteis

```bash
docker compose logs -f processing   # acompanha os logs de um serviço
docker compose restart ingestion    # reinicia um serviço
docker compose down                 # para tudo e mantém os dados
docker compose down -v              # para tudo e APAGA os dados
```

Com a plataforma no ar, a documentação da API fica em http://localhost:8000/docs e o status em http://localhost:8000/health.

---

## Como validar

### Testes unitários

```bash
cd services/processing      # ou acquisition-agent, ou decision-engine
pip install -r requirements.txt
python -m pytest -q
```

### Mensagens no Redis

```bash
docker compose exec redis redis-cli XLEN eeg.raw.v1          # cresce cerca de 8 por segundo
docker compose exec redis redis-cli XINFO GROUPS eeg.raw.v1  # "lag" e "pending" perto de 0
```

### Dados no PostgreSQL

```bash
docker compose exec postgres psql -U neuro -d neurotech
```

```sql
-- Continuidade: 0 = nenhuma lacuna entre os blocos gravados
SELECT session_id, max(seq) + 1 - count(*) AS chunks_perdidos
FROM raw_eeg_chunks GROUP BY session_id;

-- Estados emitidos
SELECT state, count(*) FROM device_commands GROUP BY state;
```

<details>
<summary><b>Mais consultas</b></summary>

```sql
-- Volume por tabela
SELECT (SELECT count(*) FROM raw_eeg_chunks) AS raw,
       (SELECT count(*) FROM device_metrics) AS metrics,
       (SELECT count(*) FROM eeg_features) AS features,
       (SELECT count(*) FROM device_commands) AS commands;

-- Conexões por sessão (mais de 1 = houve reconexão)
SELECT session_id, count(DISTINCT connection_id) AS conexoes
FROM raw_eeg_chunks GROUP BY session_id;

-- Qualidade por minuto
SELECT date_trunc('minute', window_end_at) AS minuto,
       round(avg(quality_score)::numeric, 2) AS qualidade,
       sum((NOT quality_usable)::int) AS janelas_ruins
FROM eeg_features GROUP BY 1 ORDER BY 1 DESC LIMIT 10;
```

</details>

### Teste de resiliência

```bash
docker compose stop postgres     # espere 20 s: o site continua funcionando
docker compose start postgres    # a ingestão grava o que ficou acumulado
```

Rode de novo a consulta de `chunks_perdidos`. O resultado deve continuar em **0**.

---

## Desafios e limitações

O maior desafio é **separar o cérebro de tudo o que não é cérebro**.

| Desafio | O que acontece | Como o projeto lida hoje |
|---|---|---|
| **Piscadas e olhos** | O eletrodo fica acima do olho, e piscar gera picos | Janelas com amplitude muito alta são descartadas; se persistir, a luz fica cinza |
| **Músculos do rosto** | Mandíbula e testa contraídas imitam beta e gamma | Gamma fica fora da decisão e picos fortes são barrados. Contrações leves **ainda podem passar como beta** |
| **Eletrodo seco** | Cabelo, suor e pressão mudam o contato | O indicador de contato entra na nota de qualidade |
| **Cada cérebro é diferente** | A linha de base muda entre pessoas e dias | Calibração a cada sessão e comparação relativa |
| **Oscilações e quedas** | O EEG varia a cada segundo e o Bluetooth pode cair | Suavização, confirmação por 3 janelas e reconexão automática |

Outras limitações desta versão:

- Um único canal na testa não permite controle fino nem reconhecer movimentos imaginados com confiança.
- A "confiança" exibida no painel é uma heurística, não uma probabilidade.
- O contrato de dados aceita vários canais, mas o processamento atual usa um por vez.

---

## Próximos passos

**Atuadores, do mais simples ao mais complexo:**

| Etapa | Controle | O que exige |
|---|---|---|
| 💡 Bastão de luz físico | Cor e intensidade | ESP32 via MQTT; o MindWave basta |
| 🚗 Carrinho de brinquedo | Andar, parar, virar | MindWave no limite |
| 🖱️ Mouse | Cursor em 2 eixos e clique | Headset multicanal |
| 🦾 Braço mecânico | Movimentos contínuos | Headset multicanal e IA |

**Plataforma e IA:**

- [ ] `mqtt-gateway` com Mosquitto e ESP32, usando o mesmo `device.command.v1`
- [ ] Coleta com tarefas rotuladas (olhos fechados × tarefa mental)
- [ ] Modelo para reconhecer piscadas, tensão muscular e movimento
- [ ] Classificador de estados, mantendo as regras atuais como proteção
- [ ] Piscadas intencionais como comando
- [ ] Migrations com Alembic
- [ ] TimescaleDB, se o volume de dados brutos crescer

---

## Estrutura do repositório

```text
.
├── docker-compose.yml        # orquestração
├── docs/contracts.md         # contratos de eventos versionados
└── services/
    ├── acquisition-agent/    # headset e simulador
    ├── ingestion/            # validação e gravação
    ├── processing/           # filtros, bandas e qualidade
    ├── decision-engine/      # calibração e regras
    └── web-gateway/          # API, WebSocket e LED virtual
```

Cada serviço tem seu próprio `Dockerfile`, dependências e configuração. Não há biblioteca compartilhada: o que os une são os contratos de eventos. A repetição de módulos pequenos, como `logging_setup.py`, é intencional e mantém os serviços independentes.

---

## Autoria

Desenvolvido por **Yasmin Rocha**.

Apresentação visual por **Yasmin Rocha** [Demo Neuroled](https://canva.link/z87o1fyx6p0qe1v)

Projeto independente, sem vínculo com a NeuroSky ou com os detentores da marca ARMY Bomb.

