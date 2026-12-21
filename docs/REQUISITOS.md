# Levantamento de Requisitos — HA Vision (Detecção Humana & Reconhecimento Facial Nativo no Home Assistant)

> **Data:** 2026-12-20  
> **Objetivo:** Substituir o Frigate por uma solução leve, focada apenas em **detecção de pessoas** e **reconhecimento facial**, com **todo o gerenciamento e treino de rostos dentro do próprio Home Assistant** (sem senhas extras, sem UI externa e sem sobrecarga de NVR).

---

## 1. Contexto Atual e Motivação

### 1.1. Problemas com o Frigate no cenário atual
1. **Complexidade desnecessária:** O NVR (`10.0.0.10`) já faz toda a gravação contínua. O Frigate está rodando com `record.enabled: false` apenas para detectar pessoas e rostos.
2. **Experiência fragmentada:** Para revisar tentativas, treinar rostos ou corrigir identificações, é necessário sair do Home Assistant, acessar outra porta/UI e manter outra autenticação.
3. **Poluição de entidades:** Com 5 câmeras, o Frigate cria mais de 140 entidades no Home Assistant, enquanto o uso real se concentra em ~15 entidades úteis.

### 1.2. Ambiente real levantado no Home Assistant (`10.0.0.200`)
- **Home Assistant:** `core-2026.12.2` (`Home Assistant Container` / Docker, x86_64, Python `3.14.10`).
- **Hardware do servidor (`10.0.0.200`):** Intel Core i5-8500 com **iGPU Intel UHD 630** (`/dev/dri/renderD128` com suporte a VAAPI e OpenVINO).
- **Câmeras atuais:**
  - 5 câmeras RTSP do NVR (`10.0.0.10:554`, com stream principal e substream):
    1. `recepcao_assistencia` (canal 2)
    2. `fachada_assistencia` (canal 3)
    3. `laboratorio` (canal 4)
    4. `cozinha` (canal 6)
    5. `sala_de_janta` (canal 7)
  - 2 campainhas já integradas no HA (candidatas futuras):
    6. `camera.campainha_assistencia`
    7. `camera.campainha_casa`
- **Pessoas já monitoradas:** `Maxuel`, `Debora`, `Dominik`, `Luadson`.
- **Uso real em automações:**
  - `automation.iluminacao_presenca_inteligente_escritorio_laboratorio_e_cozinha` depende de `binary_sensor.laboratorio_person_occupancy` em conjunto com sensor mmWave para ligar/desligar a luz do laboratório sem falsos positivos/negativos.
  - Sensores de última câmera por pessoa (`sensor.*_last_camera`) e último rosto por câmera (`sensor.*_last_recognized_face`).

---

## 2. Pesquisa de Mercado — Já existe algo pronto?

| Solução existente | Faz detecção contínua de pessoas? | Faz reconhecimento facial local? | Treino/gestão de rostos 100% na UI do HA? | Limitação principal |
| :--- | :---: | :---: | :---: | :--- |
| **Frigate (0.16–0.18)** | Sim | Sim | Não (UI e login separados) | Pesado (NVR completo), exige gerenciar rostos fora do HA |
| **Double Take / FaceID + CompreFace / Mnemos** | Não (depende do Frigate ou trigger externo) | Sim | Não (UI separada) | Multiplica serviços/containers e mantém UI fora do HA |
| **HA Video Vision / LLM Vision / Gemini / Ollama** | Não (baseado em snapshot/evento) | Parcial (VLM, sem embeddings) | Não | Lento/caro para presença contínua (`occupancy`) e fraco para identidade facial consistente |
| **Viseron / Scrypted** | Sim | Parcial | Não | Mesma complexidade de NVR externo do Frigate |
| **dlib_face_identify (HA antigo)** | Não | Sim (legado) | Não | Removido do HA Core, obsoleto e lento em CPU |

**Conclusão:** Não existe hoje uma integração madura que una **detecção contínua leve de pessoas + reconhecimento facial por embeddings + painel nativo de treino dentro do próprio Home Assistant** sem depender de Frigate ou outra UI externa. Construir uma solução sob medida faz total sentido.

---

## 3. Requisitos Funcionais (RF)

### 3.1. Leitura de Câmeras e Pré-processamento
- **RF01 — Suporte a múltiplas fontes de câmera:** Permitir cadastrar câmeras por URL RTSP (com suporte a stream principal + substream) ou selecionando entidades `camera.*` / `go2rtc` já existentes no Home Assistant.
- **RF02 — Estratégia de dois streams (economia de recursos):** Opcionalmente usar substream (baixa resolução) para detecção de movimento/pessoa e puxar frame do stream principal (alta resolução) apenas quando uma pessoa for detectada para fazer o reconhecimento facial com nitidez.
- **RF03 — Reconexão automática:** Recuperar automaticamente quedas de RTSP sem travar outras câmeras e reportar saúde/status da câmera.
- **RF04 — FPS e horário/modo configuráveis:** Configurar taxa de análise por câmera (ex.: 2 a 5 FPS) e permitir ligar/desligar detecção por câmera via entidade `switch`.

### 3.2. Detecção de Pessoas (Humano)
- **RF05 — Detecção de presença humana (`occupancy`):** Detectar presença de pessoas por câmera com histerese configurável (ex.: confirmação em N frames seguidos para evitar falso positivo e debounce/cooldown para desligar).
- **RF06 — Contagem de pessoas:** Informar quantidade atual de pessoas detectadas na câmera (`person_count`).
- **RF07 — Pré-filtro de movimento (economia de CPU/GPU):** Só acionar inferência de IA quando houver mudança relevante de pixels (ou verificação periódica de heartbeat a cada X segundos para pessoas paradas).
- **RF08 — Filtro por área/zona (v1.1):** Permitir ignorar regiões irrelevantes (máscara simples) ou definir zona de interesse por câmera.

### 3.3. Reconhecimento Facial
- **RF09 — Detecção e extração de embeddings faciais:** Quando uma pessoa for detectada, localizar o rosto, filtrar por tamanho mínimo (ex.: `>= 64x64` ou `80x80 px`) e nitidez (filtro de borrão/Laplaciano) antes de tentar reconhecer.
- **RF10 — Comparação com base local de rostos:** Comparar embeddings (similaridade de cosseno) contra pessoas cadastradas, com limiar configurável (`recognition_threshold`).
- **RF11 — Fila de rostos recentes / desconhecidos:** Salvar automaticamente recortes (crops) das melhores tentativas (conhecidas com baixa confiança ou desconhecidas), com retenção configurável (ex.: últimos N rostos ou últimos 3 dias) para evitar lotar o disco.
- **RF12 — Reconhecimento rápido e rastreamento por evento:** Evitar reprocessar o mesmo rosto dezenas de vezes por segundo (cooldown por câmera/pessoa).

### 3.4. Gestão 100% Nativa no Home Assistant (Painel + Config Flow)
- **RF13 — Painel lateral nativo no Home Assistant:** Registrar um painel próprio na barra lateral do HA (usando a autenticação do próprio HA — **sem login/senha separado**).
- **RF14 — Triagem de rostos em 1 clique:** No painel, exibir os rostos capturados recentemente (com miniatura, câmera, data/hora, melhor palpite e % de confiança) permitindo:
  - **Confirmar / Atribuir a uma pessoa** existente;
  - **Criar nova pessoa** direto da foto;
  - **Descartar / Apagar** (falso positivo ou foto borrada).
- **RF15 — Cadastro e gestão de pessoas:**
  - Listar pessoas cadastradas e suas fotos de referência;
  - Vincular opcionalmente a uma entidade `person.*` nativa do Home Assistant;
  - Fazer **upload manual de fotos** (do celular/PC) para treinar uma pessoa sem esperar ela passar na câmera;
  - Remover amostras ruins e recalcular o embedding médio/índice instantaneamente (sem reiniciar).
- **RF16 — Configuração pela UI (Config Flow / Options Flow):** Adicionar/editar câmeras e ajustar limiares (FPS, confiança de pessoa, confiança de rosto, tamanho mínimo do rosto, filtro de borrão) diretamente pela interface do HA.

### 3.5. Entidades e Eventos no Home Assistant
Entidades enxutas e previsíveis (evitando a explosão de entidades do Frigate):

- **Por câmera (`<cam>`):**
  - `binary_sensor.<cam>_person_occupancy` — Presença de pessoa (`on`/`off`, `device_class: occupancy`)
  - `sensor.<cam>_person_count` — Quantidade de pessoas no quadro
  - `sensor.<cam>_last_recognized_face` — Nome da última pessoa reconhecida (atributos: confiança, timestamp, `person_entity_id`)
  - `image.<cam>_last_person` — Último snapshot com pessoa detectada
  - `image.<cam>_last_face` — Último recorte de rosto detectado
  - `switch.<cam>_detection` — Habilita/desabilita análise nessa câmera
- **Por pessoa cadastrada (`<pessoa>`):**
  - `sensor.<pessoa>_last_camera` — Última câmera onde a pessoa foi vista (atributos: timestamp, confiança)
- **Eventos no barramento do HA:**
  - `ha_vision_person_detected` (camera, count, timestamp)
  - `ha_vision_face_recognized` (camera, person, confidence, known: true/false, snapshot_id)

---

## 4. Requisitos Não Funcionais (RNF)

- **RNF01 — Performance no hardware alvo:** Suportar 5 câmeras simultâneas no **Intel Core i5-8500 (UHD 630)** usando aceleração por hardware (OpenVINO + VAAPI/FFmpeg ou ONNX Runtime) consumindo **menos CPU/RAM** que o Frigate (meta: < 25% CPU média, < 1 GB RAM).
- **RNF02 — Latência baixa para automação de luzes:** Detecção de pessoa deve atualizar `binary_sensor.<cam>_person_occupancy` em **< 1,5 segundo** (crítico para automação do Laboratório).
- **RNF03 — Estabilidade do Home Assistant:** Um erro de câmera, FFmpeg ou biblioteca C++ de IA **nunca pode derrubar ou travar o processo do Home Assistant**.
- **RNF04 — 100% local e privado:** Nenhuma imagem ou dado biométrico sai da rede local.
- **RNF05 — Sem gravação de vídeo:** Armazenar apenas banco leve (SQLite/JSON + embeddings) e snapshots/crops temporários com limpeza automática.
- **RNF06 — Manutenibilidade e compatibilidade:** Funcionar com Home Assistant Container em Python 3.14+ sem depender de compilação manual dentro do container oficial do HA.

---

## 5. Análise de Arquitetura

### Por que NÃO rodar a inferência neural diretamente dentro do processo do Home Assistant?
O Home Assistant Container atual roda **Python 3.14.10** (e atualiza com frequência). Colocar `opencv`, `openvino`/`onnxruntime`, `insightface` e 5 pipelines FFmpeg dentro do processo principal do HA causa 4 problemas graves:
1. **Quebra em atualizações do HA:** Bibliotecas nativas de IA (OpenVINO/ONNX/InsightFace) frequentemente demoram meses para ter wheels para versões novas do Python (como 3.14).
2. **Risco de crash total da casa:** Um segfault em driver VAAPI/OpenVINO derrubaria todo o Home Assistant.
3. **Acesso à GPU (`/dev/dri`):** Mantém o container do HA limpo, sem precisar passar dispositivos de GPU para ele.
4. **Event loop bloqueado:** Decodificação contínua de 5 streams RTSP compete com o loop assíncrono do HA.

### Arquitetura Recomendada: "Motor Enxuto + Integração/Painel 100% no HA"

```text
+-------------------------------------------------------------------+
|  Home Assistant (10.0.0.200:8123)                                 |
|  +-------------------------------------------------------------+  |
|  | Custom Integration: custom_components/ha_vision             |  |
|  | - Config Flow (câmeras, limiares, conexão com engine)       |  |
|  | - Entidades (occupancy, count, last_face, last_camera, img) |  |
|  | - Painel Lateral Nativo (Web Component JS/Lit no próprio HA)|  |
|  |   -> Triagem de rostos em 1 clique, Pessoas, Upload, Status |  |
|  | - Proxy HTTP/WS autenticado pelo próprio login do HA        |  |
|  +-----------------------------^-------------------------------+  |
+--------------------------------|----------------------------------+
                                 | HTTP REST + WebSocket (rede interna Docker)
+--------------------------------v----------------------------------+
|  Container leve: ha-vision-engine (Python 3.11/3.12 + /dev/dri)   |
|  - SEM UI própria e SEM login extra (só conversa na rede interna) |
|  - Leitor RTSP (FFmpeg/VAAPI ou PyAV) com motion pre-filter       |
|  - Detector de Pessoas: YOLO11n / YOLOv8n (OpenVINO INT8/FP16)    |
|  - Detector de Rosto + Embeddings: InsightFace (SCRFD + ArcFace)  |
|  - Filtro de qualidade (área mínima + nitidez Laplaciana)         |
|  - Armazenamento: SQLite + pasta /data/faces (embeddings + crops) |
+-------------------------------------------------------------------+
```

**Vantagens dessa arquitetura:**
- Para você, **tudo parece 100% nativo dentro do Home Assistant** (uma única tela, mesmo login, mesmo app do celular).
- O container `ha-vision-engine` é minúsculo, isolado, usa sua GPU Intel UHD 630 (`/dev/dri`) com Python estável (3.11/3.12) e não tem interface nem senha para lembrar.
- Zero dependência de MQTT se não quiser (comunicação direta via WebSocket/REST entre integração e engine).

---

## 6. Decisões Arquiteturais Finalizadas

1. **Arquitetura:** ✅ Confirmado o modelo em **2 peças** — container leve `ha-vision-engine` (Python 3.12, sem UI, REST + WebSocket na rede interna) + Custom Component `custom_components/ha_vision` com painel lateral nativo no Home Assistant.
2. **Aceleração / Hardware:** ✅ Confirmado uso da **iGPU Intel UHD 630 (`/dev/dri`) com OpenVINO** (`device: AUTO`, com fallback automático para CPU) e decodificação RTSP opcional via FFmpeg VAAPI (`hwaccel: vaapi|none`).
3. **Estratégia de Streams:** ✅ Confirmado **dual-stream sob demanda** — substream (`detect_url`) para pré-filtro de movimento e detecção contínua de pessoas (YOLO11n), acionando o stream principal (`record_url`) apenas quando há presença detectada (ou sob demanda no `identify`) para reconhecimento facial (SCRFD + ArcFace `buffalo_l`). Se `record_url` não for informado, opera em single-stream normalmente.
4. **Câmeras no escopo inicial:** ✅ Suporte simultâneo a **câmeras RTSP do NVR** (incluindo as 5 câmeras principais) e a **entidades `camera.*` do Home Assistant** (como as campainhas) via Config Subentries.
5. **Compatibilidade de nomes de entidades:** ✅ Confirmado `has_entity_name = True` com `translation_key`, mantendo nomes limpos e compatíveis com automações existentes (ex.: `binary_sensor.laboratorio_person_occupancy`, `sensor.laboratorio_person_count`, `sensor.laboratorio_last_recognized_face`, `sensor.maxuel_last_camera`).
6. **Nome do projeto / domínio da integração:** ✅ Finalizado como **HA Vision** (domínio `ha_vision`).

---

## 7. Roadmap Sugerido

### Fase 1 — MVP (Motor + Detecção de Pessoas + Reconhecimento Básico)
- Engine Python (Docker com `/dev/dri` + OpenVINO): leitura RTSP, pré-filtro de movimento, detecção de pessoa (YOLO) e detecção/embedding facial (InsightFace).
- Banco SQLite + API REST/WebSocket (listar câmeras, eventos em tempo real, cadastrar/rotular/apagar rostos, servir thumbnails).
- Testes locais com suas câmeras reais e medição de CPU/GPU/latência.

### Fase 2 — Integração Home Assistant (Entidades + Config Flow)
- `custom_components/<dominio>`: conexão WebSocket em tempo real com o engine, criação automática de entidades (`occupancy`, `person_count`, `last_recognized_face`, `last_camera`, `image`, `switch`).
- Migração da automação do Laboratório (`Iluminação - Presença Inteligente`) para validar em produção.

### Fase 3 — Painel Nativo no Home Assistant (Experiência 100% Integrada)
- Painel lateral nativo no HA (sem senha extra):
  - Fila de rostos recentes com triagem em 1 clique (Atribuir / Nova Pessoa / Descartar);
  - Gestão de pessoas (upload manual de fotos, ver/excluir amostras, vínculo com `person.*`);
  - Status das câmeras e ajuste fino de sensibilidade/nitidez.

### Fase 4 — Refinamentos (v1.1+)
- Suporte a zonas/máscaras simples direto no painel;
- Reaproveitamento das fotos já treinadas no Frigate (script de importação dos rostos existentes!);
- Integração com as campainhas (`camera.campainha_assistencia` e `camera.campainha_casa`).
