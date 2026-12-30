# Guia de Uso — HA Vision

O **HA Vision** traz detecção contínua de pessoas e reconhecimento facial local **100% integrados ao Home Assistant**, sem precisar sair do painel, sem senhas extras e sem manter um NVR pesado.

---

## 1. Acessando o painel nativo

Após configurar a integração em **Configurações → Dispositivos e serviços → HA Vision**, um novo item **HA Vision** (ícone de reconhecimento facial) aparece diretamente na barra lateral do Home Assistant — tanto no computador quanto no aplicativo móvel **Home Assistant Companion**.

O painel é protegido pela autenticação nativa de **administrador** do Home Assistant e possui atualização em tempo real. Ele está organizado em **4 abas**:

1. **Triagem**
2. **Pessoas**
3. **Câmeras**
4. **Ajustes**

---

## 2. Aba Triagem — Revisão de rostos em 1 clique

Sempre que uma câmera captura um rosto desconhecido — ou reconhecido com confiança próxima ao limiar configurado — o melhor recorte (*best-shot*) aparece na fila de **Triagem**.

Cada cartão exibe:
- **Miniatura do rosto** (e visualização do contexto/snapshot quando disponível);
- **Câmera** e **data/hora** da captura;
- **Melhor palpite** e **percentual de confiança** (se houver pessoa cadastrada semelhante);
- **Indicadores de qualidade** (nitidez, estabilidade/rosto parado, tamanho em pixels).

### Ações disponíveis em cada cartão
- **Confirmar**: quando o sistema já sugeriu a pessoa correta, um clique confirma e promove o recorte como nova amostra de treino, atualizando o índice instantaneamente (sem reiniciar).
- **Atribuir**: escolha uma pessoa já cadastrada no menu suspenso e clique em **Atribuir**.
- **Nova pessoa**: digite o nome diretamente no campo inline para criar uma nova pessoa já com aquela foto como primeira amostra.
- **Descartar**: remove o rosto da fila de triagem (ideal para visitantes ocasionais, reflexos ou falsos positivos).

### Descarte em lote, paginação e zoom
- Marque as caixas de seleção dos rostos indesejados (ou use **Selecionar todos**) e clique em **Descartar selecionados** para limpar a fila rapidamente — sem perder o que estiver digitando em outros cartões.
- Quando houver mais de **60 rostos** na fila, use os botões **Anterior** e **Próxima** no rodapé para navegar pelas páginas.
- Clique em qualquer recorte de rosto, cena completa, amostra de pessoa ou prévia de câmera para abrir a imagem em **zoom (tela cheia)** (pressione `Esc` ou clique fora para fechar).

---

## 3. Aba Pessoas — Cadastro, vínculo e treino

Nesta aba você gerencia todas as pessoas conhecidas pelo sistema.

### Gerenciamento básico
- **Criar pessoa**: informe o nome e, opcionalmente, vincule a uma entidade `person.*` nativa do Home Assistant (ex.: `person.maxuel`).
- **Renomear ou alterar vínculo**: atualize o nome ou a entidade `person.*` vinculada diretamente na lista.
- **Excluir pessoa**: remove a pessoa e todas as amostras de treino associadas (recalculando o índice na hora).
- **Galeria de amostras**: expanda uma pessoa para ver todas as fotos usadas no reconhecimento, suas métricas de qualidade e excluir amostras ruins (borradas, muito escuras ou de ângulo ruim).

### Duas formas de treinar uma pessoa

#### A) Upload de foto (PC ou celular)
Clique em **Enviar foto** no cartão da pessoa. No celular, você pode escolher uma foto da galeria ou abrir a câmera frontal diretamente.

Antes de aceitar a foto, o motor valida automaticamente os portões de qualidade. Se a imagem for rejeitada, o painel informa o motivo exato:
- **Nenhum rosto encontrado** (`no_face`): aproxime o rosto ou melhore a iluminação.
- **Mais de um rosto na foto** (`multiple_faces`): envie uma foto contendo apenas a pessoa sendo cadastrada.
- **Foto borrada** (`blurry`): mantenha a câmera firme e evite movimento.
- **Rosto muito pequeno** (`too_small`): aproxime-se da câmera ou use uma imagem com maior resolução.
- **Rosto fora de ângulo** (`not_frontal`): olhe de frente para a câmera, sem inclinar demais a cabeça.
- **Baixa confiança na detecção** (`low_confidence`): melhore a luz frontal e evite contraluz ou obstruções.

#### B) Treinar pela câmera
Clique em **Treinar pela câmera**, selecione uma câmera configurada e peça para a pessoa ficar parada olhando em direção à lente por alguns segundos. O HA Vision captura o melhor quadro nítido e estável automaticamente e já adiciona como amostra da pessoa.

---

## 4. Boas práticas para fotos de treino

A precisão do reconhecimento depende muito mais da **qualidade** das amostras do que da quantidade:

1. **Rosto o mais parado possível**: evite fotos tiradas andando ou virando a cabeça. No monitoramento contínuo, o motor exige **estabilidade em 3 quadros consecutivos** (parado antes, durante e depois do frame selecionado) e nitidez real na região interna do rosto/olhos — descartando automaticamente quadros borrados por movimento.
2. **Olhando de frente (frontal)**: mantenha o rosto voltado para a câmera, sem rotação lateral excessiva (`max_yaw`), sem cabeça torta (`max_roll_deg`) e sem olhar muito para baixo ou para cima (`max_pitch`).
3. **Boa iluminação uniforme**: prefira luz frontal natural ou ambiente bem iluminado; evite janelas fortes atrás da pessoa (contraluz) ou sombras duras sobre os olhos.
4. **Sem borrão e bom enquadramento**: o rosto deve estar bem focado e ocupar boa parte da foto (mínimo de 80×80 px no recorte).
5. **3 a 5 amostras variadas por pessoa**: inclua pequenas variações reais do dia a dia (com e sem óculos, luz diurna e luz artificial, ou amostras promovidas das próprias câmeras pela aba **Triagem**). Evite acumular dezenas de fotos quase idênticas ou de baixa qualidade — se uma foto estiver ruim, remova-a na galeria da pessoa.

---

## 5. Aba Câmeras — Monitoramento e identificação sob demanda

Você pode adicionar novas câmeras diretamente nesta aba clicando em **+ Adicionar câmera** — escolhendo entre origem **RTSP** (com suporte a placeholders de senha como `{HA_VISION_NVR_PASSWORD}`) ou uma entidade **`camera.*` do Home Assistant**, além de configurar `FPS de detecção` e `FPS facial`.

Cada câmera cadastrada aparece em um cartão com:
- **Status da câmera** (`online`, `offline`, `disabled`, `starting`, `error`) e **presença humana** (`Ocupado` / `Livre`);
- **Contagem atual de pessoas** no enquadramento;
- **Último rosto reconhecido** (com percentual de confiança);
- **Pré-visualização ao vivo (`Ao vivo`)**: exibe o snapshot atual da câmera quando está online, com atualização suave a cada 10 segundos (sem piscar e pausada automaticamente ao sair da aba) e botão manual de atualização;
- **Últimas capturas**: miniaturas compactas da **Última pessoa** e do **Último rosto** (exibidas apenas quando já existe captura, sem requisições 404);
- **Interruptor de detecção contínua**: liga/desliga o monitoramento contínuo daquela câmera (equivale à entidade `switch.<camera>_detection`);
- **Botão "Quem é?"**: executa uma identificação imediata (*best-shot*) na câmera — **mesmo se a detecção contínua estiver desligada** — e exibe os rostos encontrados com nome, confiança (%) e qualidade.

---

## 6. Aba Ajustes — Saúde do motor e configuração avançada

Mostra em tempo real:
- Status da conexão com o `ha-vision-engine`, dispositivo de aceleração em uso (ex.: OpenVINO GPU/CPU) e resumo de entidades;
- Limiares atuais de reconhecimento e qualidade (confiança mínima, nitidez na região interna/olhos, tamanho mínimo do rosto, estabilidade em 3 quadros, pose frontal com `max_yaw`/`max_pitch`/`max_roll_deg` e retenção da fila de triagem);
- Atalho direto para a página nativa da integração em **Configurações → Dispositivos e serviços → HA Vision**, onde você adiciona/edita câmeras e ajusta todos os parâmetros via *Options Flow* do Home Assistant.

---

## 7. Assist (Voz) — Perguntando "Quem está na recepção?"

O HA Vision registra a intenção nativa `HaVisionWhoIsThere` no Assist do Home Assistant.

Após copiar os arquivos de frases personalizadas (`ha_config/custom_sentences/pt-BR/ha_vision.yaml` e/ou `en/ha_vision.yaml`) para `/config/custom_sentences/` e recarregar o Assist, você pode perguntar naturalmente:

- *"Quem está na recepção?"*
- *"Quem está no laboratório?"*
- *"Quem é na fachada?"*
- *"Olhe quem está na cozinha"*

O nome falado pode corresponder ao **nome da câmera**, ao **slug** ou à **área do Home Assistant** onde o dispositivo da câmera está associado. O Assist aciona o reconhecimento imediato e responde naturalmente (ex.: *"Estou vendo Maxuel na Recepção (92%)."* ou *"Há uma pessoa desconhecida na Recepção."*).

---

## 8. Uso em Automações e Dashboards

### Entidades criadas

| Entidade | Descrição |
| :--- | :--- |
| `binary_sensor.<cam>_person_occupancy` | Presença humana (`on`/`off`, `device_class: occupancy`) |
| `sensor.<cam>_person_count` | Quantidade atual de pessoas no quadro |
| `sensor.<cam>_last_recognized_face` | Último rosto reconhecido (atributos: `confidence`, `timestamp`, `person_id`, `person_entity_id`, `known`, `face_id`) |
| `image.<cam>_last_person` | Último snapshot com pessoa detectada |
| `image.<cam>_last_face` | Último recorte facial detectado |
| `switch.<cam>_detection` | Liga/desliga a detecção contínua da câmera |
| `switch.<cam>_attention` | Detectar olhar: avisa quando alguém conhecido olha de frente para a câmera por 1 segundo. Vem desligado, porque mantém o vídeo principal aberto enquanto houver alguém |
| `button.<cam>_identify` | Dispara identificação sob demanda na câmera |
| `sensor.<pessoa>_last_camera` | Última câmera onde a pessoa foi vista (criado dinamicamente por pessoa) |

### Eventos no barramento do Home Assistant
- `ha_vision_person_detected`: disparado ao detectar pessoas (`camera`, `count`, `timestamp`).
- `ha_vision_face_recognized`: disparado ao reconhecer um rosto (`camera`, `person`, `person_id`, `confidence`, `known`, `face_id`, `timestamp`).

- `ha_vision_attention`: disparado quando alguém conhecido olha de frente para a câmera por 1 segundo, com **Detectar olhar** ligado (`camera`, `person`, `person_id`, `confidence`, `timestamp`). Só dispara de novo depois que a pessoa desviar o olhar.

### Exemplo 1 — Automação com `ha_vision.identify` (resposta estruturada)

O serviço `ha_vision.identify` retorna os rostos identificados na câmera em uma variável de resposta (`response_variable`), ideal para campainhas ou notificações inteligentes:

```yaml
alias: Campainha — Identificar quem está na fachada
trigger:
  - platform: state
    entity_id: binary_sensor.fachada_assistencia_person_occupancy
    to: "on"
action:
  - action: ha_vision.identify
    data:
      camera: fachada_assistencia
      duration_s: 3.0
    response_variable: visao
  - action: notify.mobile_app_seu_celular
    data:
      title: "Movimento na Fachada"
      message: >-
        {% set conhecidos = visao.results | selectattr('known') | map(attribute='person') | list %}
        {% if conhecidos %}
          Detectado: {{ conhecidos | join(', ') }}
        {% elif visao.results | length > 0 %}
          Pessoa desconhecida detectada na fachada.
        {% else %}
          Pessoa detectada, mas sem rosto visível no momento.
        {% endif %}
```

### Exemplo 2 — Capturar amostra de treino por serviço (`ha_vision.capture_sample`)

```yaml
action: ha_vision.capture_sample
data:
  camera: recepcao_assistencia
  person: Maxuel
  duration_s: 3.0
```

### Exemplo 3 — Classificar um olhar detectado (`ha_vision.label_gaze`)

```yaml
action: ha_vision.label_gaze
data:
  camera: "{{ trigger.event.data.camera }}"
  timestamp: "{{ trigger.event.data.timestamp }}"
  intended: false  # não era para a câmera
```

A foto e os ângulos do rosto ficam em `data/gaze/intended` ou `data/gaze/unintended`, no motor, para
ajustar a detecção depois. São guardados os 300 mais recentes de cada tipo; olhares não classificados
não são gravados. O blueprint **Comando de voz pela câmera** do XM NVR faz isso sozinho.

### Exemplo 4 — Cartão rápido no Dashboard Lovelace

```yaml
type: entities
title: Visão — Laboratório
entities:
  - entity: binary_sensor.laboratorio_person_occupancy
    name: Presença humana
  - entity: sensor.laboratorio_person_count
    name: Pessoas no quadro
  - entity: sensor.laboratorio_last_recognized_face
    name: Último rosto
  - entity: switch.laboratorio_detection
    name: Detecção contínua
  - entity: button.laboratorio_identify
    name: Identificar agora
```

Você também pode adicionar um cartão **Picture Entity** apontando para `image.laboratorio_last_person` ou `image.laboratorio_last_face` para ver a última captura direto no seu dashboard.
