# Guia de Instalação e Uso — HA Vision

Este guia cobre a instalação completa do **HA Vision** no servidor com **Home Assistant Container** e **iGPU Intel UHD 630** (`/dev/dri`), a configuração da integração nativa no Home Assistant, os comandos de voz no **Assist** e a importação dos rostos já treinados no Frigate.

---

## Visão Geral da Arquitetura

O HA Vision funciona em **duas peças desacopladas**:

1. **`ha-vision-engine`** (container Docker leve, Python 3.12 + OpenVINO + FFmpeg/VAAPI):
   - Lê os streams RTSP (estratégia dual-stream: substream para presença humana e stream principal para reconhecimento facial de alta nitidez).
   - Executa detecção de pessoas (**YOLO11n**) e reconhecimento facial (**SCRFD + ArcFace**, `buffalo_l`) acelerados na iGPU Intel via **OpenVINO**.
   - Aplica filtro de qualidade ("rosto o mais parado possível": nitidez Laplaciana, tamanho mínimo, pose frontal e estabilidade entre frames).
   - Armazena banco SQLite (`ha_vision.db`) e recortes/snapshots em `/data` com limpeza automática por retenção.
   - Expõe apenas uma API REST + WebSocket na rede interna (`porta 8765`), **sem UI própria e sem login extra**.
2. **`custom_components/ha_vision`** (integração nativa no Home Assistant):
   - Conecta ao `ha-vision-engine` via HTTP REST + WebSocket em tempo real (`local_push`).
   - Cria entidades enxutas por câmera e por pessoa, serviços (`ha_vision.identify`, `ha_vision.capture_sample`) e intent de voz (`HaVisionWhoIsThere`).
   - Registra o painel lateral nativo **HA Vision** dentro do Home Assistant (usando a própria autenticação do HA) para triagem de rostos em 1 clique, cadastro de pessoas e upload de fotos.

---

## Pré-requisitos

- Servidor Linux x86_64 com Docker e Docker Compose v2 (ex.: Intel Core i5-8500 com iGPU **Intel UHD 630**).
- Dispositivo `/dev/dri/renderD128` disponível no host para aceleração por hardware (OpenVINO GPU + VAAPI).
- Home Assistant `2026.12+` (Container, OS ou Supervised).

Para confirmar o acesso à iGPU no host:

```bash
ls -la /dev/dri
# Esperado: card0 e renderD128
stat -c '%g' /dev/dri/renderD128
```

---

## 1. Subindo o `ha-vision-engine` via Docker Compose

No diretório `engine/` deste repositório:

```bash
cd engine
cp docker-compose.example.yml docker-compose.yml
```

Edite o arquivo `docker-compose.yml` e crie um arquivo `.env` ao lado dele (restringindo as permissões para proteger senhas e chaves):

```bash
chmod 600 .env
```

Exemplo de `.env`:

```env
HA_VISION_API_KEY=sua-chave-secreta-forte
HA_VISION_DEVICE=AUTO
HA_VISION_HWACCEL=vaapi
# Senhas de NVR/câmeras usadas via placeholder {HA_VISION_*} nas URLs RTSP:
HA_VISION_NVR_PASSWORD=senha-do-nvr
```

> **Boas práticas para deploy no NAS (Docker Compose):**
> - **Bind em localhost:** quando o Home Assistant roda no mesmo servidor/NAS, restrinja a porta em `docker-compose.yml` para `"127.0.0.1:8765:8765"` (ou use rede Docker interna) para evitar expor a porta do engine na LAN.
> - **Permissões do `.env`:** mantenha `chmod 600 .env` e passe as variáveis `HA_VISION_*` ao container via `env_file: .env` (ou seção `environment:`).
> - **Aceleração Intel iGPU (`/dev/dri`):** mantenha `devices: ["/dev/dri:/dev/dri"]`. Se o container não conseguir acessar `/dev/dri/renderD128`, adicione o GID retornado por `stat -c '%g' /dev/dri/renderD128` em `group_add:` no `docker-compose.yml`.
> - **`HA_VISION_DEVICE` e `HA_VISION_HWACCEL`:** `HA_VISION_DEVICE=AUTO` prioriza a iGPU Intel (`GPU`) com fallback automático para `CPU`; `HA_VISION_HWACCEL=vaapi` ativa decodificação RTSP por hardware no FFmpeg (altere para `none` se alguma câmera apresentar instabilidade com VAAPI).

Construa e inicie o container (o build baixa e exporta automaticamente os modelos ONNX `yolo11n.onnx`, `det_10g.onnx` e `w600k_r50.onnx` dentro da imagem):

```bash
docker compose up -d --build
```

Verifique a saúde do serviço:

```bash
curl http://127.0.0.1:8765/api/health
```

Resposta esperada:

```json
{
  "status": "ok",
  "version": "0.1.0",
  "device": "AUTO",
  "models_loaded": true,
  "cameras_count": 0,
  "persons_count": 0
}
```

---

## 2. Instalando a Integração no Home Assistant

### Opção A — Instalação manual (Home Assistant Container)

Copie a pasta `custom_components/ha_vision` para dentro do diretório `config/custom_components/` do seu Home Assistant:

```bash
cp -r custom_components/ha_vision /caminho/para/ha-config/custom_components/
```

### Opção B — Via HACS (repositório personalizado)

1. No Home Assistant, abra **HACS → Integrações → menu (⋮) → Repositórios personalizados**.
2. Adicione a URL do repositório com a categoria **Integration**.
3. Instale **HA Vision** e reinicie o Home Assistant.

### Configurando no Home Assistant

1. Reinicie o Home Assistant.
2. Acesse **Configurações → Dispositivos e Serviços → Adicionar Integração → HA Vision**.
3. Informe:
   - **Host:** IP ou nome do container do engine (ex.: `10.0.0.200` ou `ha-vision-engine` se estiverem na mesma rede Docker).
   - **Porta:** `8765`.
   - **Chave de API (`API Key`):** exatamente o valor de `HA_VISION_API_KEY` configurado no Docker Compose (ou deixe vazio se não tiver definido chave).
4. Após conectar, adicione suas câmeras diretamente pela integração (**Adicionar entrada / Câmera**):
   - **Via RTSP (recomendado para NVR):** informe a URL do **substream** (`detect_url`) e opcionalmente a URL do **stream principal** (`record_url`) para reconhecimento facial em alta resolução.
   - **Login compartilhado com o XM NVR (recomendado para NVRs XMEye):** se a integração **XM NVR** tiver um gravador com o mesmo endereço da URL (formato `rtsp://IP:554/user=...&password=...&channel=...`), o HA Vision usa automaticamente o usuário e a senha dela. Para trocar a senha, use **XM NVR > Reconfigurar**: as câmeras se atualizam sozinhas. A senha não é gravada na câmera, mas é enviada ao engine, que a guarda no banco local em `data/`.
   - **Placeholders de segredo `{HA_VISION_*}` (estilo Frigate — recomendado):** em vez de salvar a senha real do NVR no Home Assistant, use um placeholder com prefixo `HA_VISION_` (ex.: `rtsp://10.0.0.10:554/user=teste&password={HA_VISION_NVR_PASSWORD}&channel=2&stream=1.sdp?real_stream`).
     - Apenas variáveis que seguem `{HA_VISION_[A-Z0-9_]+}` são expandidas, exclusivamente dentro do `ha-vision-engine` no momento de montar o comando FFmpeg/FFprobe.
     - Configurações salvas, API, logs e diagnósticos preservam o placeholder (e mascaram automaticamente credenciais `user:pass@` e parâmetros como `password=`, `token=`, `api_key=`).
     - Se uma variável `{HA_VISION_*}` referenciada estiver ausente ou vazia no container, a câmera entra em status `error` com a mensagem `missing env HA_VISION_...` sem derrubar o engine.
   - **Via entidade `camera.*` do HA:** selecione diretamente uma câmera já existente (ex.: `camera.campainha_assistencia`).
5. Ajuste os limiares globais (confiança de reconhecimento, nitidez mínima, tamanho mínimo do rosto, janela de melhor foto, retenção) em **Configurar (Options)** sempre que quiser.

### Entidades Criadas Automaticamente

Para cada câmera (ex.: `Laboratorio`):
- `binary_sensor.laboratorio_person_occupancy` — Presença de pessoa (`on`/`off`, compatível com automações de iluminação)
- `sensor.laboratorio_person_count` — Quantidade de pessoas detectadas
- `sensor.laboratorio_last_recognized_face` — Última pessoa reconhecida (atributos: `confidence`, `timestamp`, `person_id`, `person_entity_id`, `known`, `face_id`)
- `image.laboratorio_last_person` — Último snapshot com pessoa detectada
- `image.laboratorio_last_face` — Último recorte facial
- `switch.laboratorio_detection` — Liga/desliga análise contínua da câmera
- `button.laboratorio_identify` — Dispara identificação imediata sob demanda

Para cada pessoa cadastrada (ex.: `Maxuel`):
- `sensor.maxuel_last_camera` — Última câmera onde a pessoa foi vista (criado e atualizado dinamicamente conforme você gerencia pessoas no painel lateral **HA Vision**).

---

## 3. Configurando Comandos de Voz no Assist ("Quem está na câmera?")

O HA Vision registra automaticamente a intent `HaVisionWhoIsThere`. Para ativar as frases personalizadas em português (e inglês) no Assist:

1. Copie os arquivos de `ha_config/custom_sentences/` para o diretório `config/custom_sentences/` do seu Home Assistant:

```bash
mkdir -p /caminho/para/ha-config/custom_sentences/pt-BR
mkdir -p /caminho/para/ha-config/custom_sentences/en
cp ha_config/custom_sentences/pt-BR/ha_vision.yaml /caminho/para/ha-config/custom_sentences/pt-BR/
cp ha_config/custom_sentences/en/ha_vision.yaml /caminho/para/ha-config/custom_sentences/en/
```

2. Reinicie o Home Assistant (ou recarregue os intents de conversação).
3. Pergunte ao Assist:
   - *"Quem está na recepção?"*
   - *"Quem está no laboratório?"*
   - *"Olhe quem está na cozinha"*
   - *(Em inglês)* *"Who is in the kitchen?"*

O Assist chama `POST /api/cameras/{id}/identify` (mesmo que o `switch` de detecção contínua da câmera esteja desligado) e responde naturalmente com o nome da(s) pessoa(s) reconhecida(s) e o nível de confiança.

---

## 4. Importando Rostos Existentes do Frigate

Se você já treinou rostos no Frigate (ex.: `/config/clips/faces/<nome>/*.webp`), use o utilitário `engine/tools/import_frigate_faces.py`. Todas as fotos passam automaticamente pelo filtro estático de qualidade (nitidez, tamanho, pose frontal e rosto único) — fotos borradas ou de perfil são descartadas sem poluir o índice!

### Executando a partir do host (com `uv`)

```bash
cd engine
uv run --python 3.12 python tools/import_frigate_faces.py \
  --frigate-faces-dir /caminho/para/frigate/clips/faces \
  --engine-url http://10.0.0.200:8765 \
  --api-key "sua-chave-secreta-forte"
```

### Executando dentro do container `ha-vision-engine`

Caso prefira rodar diretamente pelo container (montando a pasta de rostos do Frigate como somente leitura):

```bash
docker run --rm \
  --network host \
  -v /caminho/para/frigate/clips/faces:/frigate_faces:ro \
  ha-vision-engine:latest \
  python /app/tools/import_frigate_faces.py \
    --frigate-faces-dir /frigate_faces \
    --engine-url http://127.0.0.1:8765 \
    --api-key "sua-chave-secreta-forte"
```

Ao final, o script imprime um resumo detalhado de quantas fotos foram importadas e quantas foram rejeitadas por motivo (`blurry`, `too_small`, `not_frontal`, `multiple_faces`, `no_face`, etc.).

> Use `--dry-run` se quiser apenas validar quais pastas e imagens seriam lidas antes de enviar ao engine.

---

## 5. Usando o Painel Nativo no Home Assistant

Abra **HA Vision** na barra lateral esquerda do Home Assistant:

- **Triagem (Fila de Rostos):** visualize rostos desconhecidos ou com baixa confiança capturados pelas câmeras e clique em **Confirmar / Atribuir**, **Nova Pessoa** ou **Descartar**. Ao atribuir, o índice facial é recalculado instantaneamente sem reiniciar o engine.
- **Pessoas:** cadastre novas pessoas, vincule opcionalmente à entidade `person.*` do Home Assistant, envie fotos do celular/PC, capture uma foto diretamente de uma câmera ou remova amostras ruins.
- **Câmeras:** acompanhe o status de cada stream, presença humana, último rosto reconhecido e dispare identificação manual.
