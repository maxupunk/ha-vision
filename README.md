# HA Vision

Solução leve, 100% local e privada de **detecção de pessoas** e **reconhecimento facial** integrada nativamente ao **Home Assistant**, criada para substituir o Frigate em cenários onde **já existe um NVR gravando vídeo** e o objetivo é inteligência visual (presença humana + identidade facial) com **gestão e treino de rostos 100% dentro da interface do Home Assistant** — sem UI externa e sem login separado.

## Principais Recursos

- **Arquitetura em 2 peças:** container leve `ha-vision-engine` (Python 3.12 + OpenVINO + FFmpeg/VAAPI, sem UI) + integração nativa `custom_components/ha_vision` com painel lateral no Home Assistant.
- **Aceleração por hardware Intel:** suporte nativo a iGPU Intel UHD (`/dev/dri`) via OpenVINO (YOLO11n + SCRFD + ArcFace `buffalo_l`) com fallback automático para CPU.
- **Dual-stream inteligente:** usa substream de baixa resolução com pré-filtro de movimento para presença humana (`occupancy` < 1,5s) e ativa o stream principal sob demanda para reconhecimento facial nítido.
- **Filtro "rosto o mais parado possível":** exige nitidez Laplaciana, tamanho mínimo, pose frontal (yaw/roll) e baixa movimentação entre frames antes de reconhecer ou salvar amostras.
- **Gestão 100% no Home Assistant:** painel lateral nativo para triagem de rostos em 1 clique, cadastro de pessoas, upload de fotos, captura direta pela câmera e recálculo instantâneo do índice facial.
- **Assist (comandos de voz):** pergunte *"Quem está na recepção?"* / *"Quem está no laboratório?"* diretamente ao Assist.
- **Migração facilitada do Frigate:** script `engine/tools/import_frigate_faces.py` para importar fotos já treinadas no Frigate passando pelos filtros de qualidade.

## Estrutura do Projeto

```text
ha-vision/
├── engine/                     # Container ha-vision-engine (FastAPI + OpenVINO + SQLite)
│   ├── ha_vision_engine/       # API REST/WS, serviços, SQLite store e pipeline CV
│   ├── models/                 # Scripts de exportação/download dos modelos ONNX
│   ├── tools/                  # Utilitário de importação de rostos do Frigate
│   ├── Dockerfile              # Build multi-stage com modelos embarcados e libs Intel
│   └── docker-compose.example.yml
├── custom_components/ha_vision/ # Custom Integration + Painel Lateral Nativo no HA
├── ha_config/custom_sentences/  # Frases personalizadas para Assist (pt-BR e en)
└── docs/
    ├── INSTALACAO.md           # Guia completo de instalação e uso
    └── REQUISITOS.md           # Requisitos funcionais, não funcionais e arquitetura
```

## Documentação

- [Guia de Instalação e Uso](docs/INSTALACAO.md)
- [Levantamento de Requisitos e Arquitetura](docs/REQUISITOS.md)

## Status

- **Fase atual:** Implementação completa v0.1.0 (Engine FastAPI + Pipeline OpenVINO + Integração HA + Painel Nativo + Assist + Importador Frigate).
