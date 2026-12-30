# Deploy do HA Vision no Synology NAS (Master-server)

Notas rápidas para manter e atualizar o `ha-vision-engine` no NAS Synology (`10.0.0.200`, Intel i5-8500 / UHD 630).

## Estrutura no NAS

- `/volume3/docker/ha-vision/docker-compose.yml` — cópia de [docker-compose.yml](./docker-compose.yml)
- `/volume3/docker/ha-vision/.env` — segredos locais (`chmod 600`, **nunca versionar**):
  ```env
  HA_VISION_NVR_PASSWORD=<senha-do-nvr>
  TZ=America/Sao_Paulo
  ```
- `/volume3/docker/ha-vision/data/` — banco SQLite, embeddings e snapshots persistentes
- `/volume3/docker/homeassistant/custom_components/ha_vision/` — integração customizada do Home Assistant
- `/volume3/docker/homeassistant/custom_sentences/{pt-BR,en}/ha_vision.yaml` — frases customizadas do Assist

## Rede e segurança

- A porta `8765` é exposta apenas em `127.0.0.1:8765` (acessível somente localmente pelo container `homeassistant` em `network_mode: host`, sem expor a API na rede).
- Com a integração XM NVR configurada para o mesmo gravador, o login dela substitui o das URLs e `HA_VISION_NVR_PASSWORD` deixa de ser usado.
- As URLs RTSP configuradas no Home Assistant usam o placeholder `{HA_VISION_NVR_PASSWORD}`, expandido apenas em tempo de execução pelo `ha-vision-engine` a partir do `.env` local.
- O grupo `937` (`videodriver`) concede acesso a `/dev/dri/renderD128` para aceleração Intel VAAPI / OpenVINO GPU.

## Atualizar a imagem do engine

Na estação de desenvolvimento:

```bash
docker build -t ha-vision-engine:latest engine/
docker save ha-vision-engine:latest | gzip | \
  ssh -o BatchMode=yes maxuel@10.0.0.200 'gunzip | sudo -n /usr/local/bin/docker load'
```

No NAS:

```bash
cd /volume3/docker/ha-vision
sudo -n /usr/local/bin/docker-compose up -d
curl -fsS http://127.0.0.1:8765/api/health
```

## Atualizar o componente do Home Assistant

Copiar `custom_components/ha_vision/` (sem `__pycache__`) para `/volume3/docker/homeassistant/custom_components/ha_vision/` e reiniciar o Home Assistant.

## Fala local: transcrição (`stt`) e voz (`tts`)

Servidor [Wyoming](https://www.home-assistant.io/integrations/wyoming/) com o Parakeet v3, usado pelos comandos de voz. Ocupa cerca de 1,5 GB de memória e 1 GB em disco.

1. Copiar [stt/docker-compose.yml](./stt/docker-compose.yml) para `/volume3/docker/stt/`.
2. No NAS: `cd /volume3/docker/stt && mkdir -p data tts-data && sudo -n /usr/local/bin/docker-compose up -d`. A primeira partida baixa os modelos.
3. No Home Assistant, adicionar **Wyoming Protocol** com host `127.0.0.1` duas vezes: porta `10300` (transcrição) e porta `10200` (voz).
