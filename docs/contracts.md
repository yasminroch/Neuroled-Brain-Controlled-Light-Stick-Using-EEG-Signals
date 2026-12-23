# Contratos de eventos (v1)

Todos os eventos trafegam no Redis Streams como um campo `data` com JSON.
Regras de versionamento:
- Adicionar campo opcional → mesma versão (consumidores ignoram campos desconhecidos).
- Remover/renomear/mudar tipo → **nova versão** (`eeg.raw.v2`) em um **novo stream**; os dois coexistem
  até todos os consumidores migrarem.
- Nenhum campo específico de fabricante no núcleo dos contratos de EEG (vai em `eeg.metrics.v1`, com `vendor`).

## `eeg.raw.v1`: produzido por acquisition-agent
| campo | tipo | descrição |
|---|---|---|
| schema | "eeg.raw.v1" | |
| event_id | uuid | único por mensagem |
| device_id / device_model | string | |
| session_id | uuid | uma execução do agente |
| connection_id | uuid | muda a cada reconexão |
| seq | int ≥ 0 | contador do stream na sessão (**chave de idempotência** com session_id) |
| first_sample_index | int ≥ 0 | índice absoluto da 1ª amostra na sessão |
| acquired_at | ISO-8601 UTC | instante estimado da 1ª amostra (relógio do host) |
| sample_rate_hz | int | 512 no NeuroSky |
| channels | string[] | ["FP1"] no NeuroSky; multicanal no futuro |
| samples | number[][] | uma lista por canal, mesmo tamanho |

## `eeg.metrics.v1`: produzido por acquisition-agent
`event_id, device_id, session_id, connection_id, seq, acquired_at, vendor, poor_signal (0-200),
attention, meditation (eSense proprietário, NÃO são emoções), blink_strength, bands (8 bandas ASIC, unidades arbitrárias)`.
Campos ausentes no pacote vêm como `null`.

## `eeg.features.v1`: produzido por processing
`event_id, device_id, session_id, window_start_sample, window_end_sample (exclusivo), window_start_at,
window_end_at, sample_rate_hz, processing_version, processing_params{...},
quality{score 0-1, usable, flags{...}, poor_signal},
features{time_raw{mean,std,variance,rms,ptp}, time_filtered{...}, band_power{delta..gamma},
relative_band_power{delta..gamma}, total_power}`.
Idempotência: `(session_id, window_end_sample, processing_version)`.

## `device.command.v1`: produzido por decision-engine
`event_id, issued_at, device_id, session_id, target ("virtual-led"), state, color (#rrggbb),
intensity 0-1, transition_ms, ttl_ms, confidence (heurística, pode ser null), reason, decision_version, inputs{...}`.
O consumidor (site, ESP32) **deve** voltar ao estado seguro se nenhum comando chegar dentro de `ttl_ms`.

## Streams auxiliares
- `ingestion.deadletter.v1`: mensagens inválidas com o erro de validação, para inspeção.
