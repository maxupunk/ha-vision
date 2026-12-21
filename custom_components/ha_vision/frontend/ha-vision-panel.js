/**
 * HA Vision — Native Home Assistant Sidebar Panel
 * Dependency-free ES module Web Component using Shadow DOM and HA CSS theme variables.
 */

const TRANSLATIONS = {
  pt: {
    title: "HA Vision",
    subtitle: "Detecção de Pessoas e Reconhecimento Facial Local",
    connected: "Conectado",
    disconnected: "Desconectado",
    disconnectedBanner:
      "Motor HA Vision desconectado. Os dados exibidos podem estar desatualizados.",
    reconnectRefresh: "Reconectar / Atualizar",
    pendingUpdates: "Novas atualizações disponíveis",
    applyUpdates: "Atualizar",
    refresh: "Atualizar",
    loading: "Carregando…",
    noEntry: "Nenhuma integração HA Vision configurada ou carregada.",
    openIntegrations: "Abrir Configurações da Integração",
    close: "Fechar",
    confirm: "Confirmar",
    cancel: "Cancelar",
    tabs: {
      review: "Triagem",
      people: "Pessoas",
      cameras: "Câmeras",
      settings: "Ajustes",
    },
    review: {
      heading: "Fila de Triagem de Rostos",
      empty: "Nenhum rosto pendente de triagem no momento.",
      emptyFiltered: "Nenhum rosto encontrado neste filtro.",
      filterPending: "Pendentes",
      filterAssigned: "Atribuídos",
      filterDiscarded: "Descartados",
      selectAll: "Selecionar todos",
      clearSelection: "Limpar seleção",
      bulkDiscard: "Descartar selecionados",
      confirmAs: "Confirmar",
      assignTo: "Atribuir",
      selectPerson: "Escolher pessoa…",
      newPersonPlaceholder: "Nome da nova pessoa…",
      createAndAssign: "Criar e atribuir",
      discard: "Descartar",
      deletePermanently: "Apagar",
      confirmDeleteFace: "Apagar definitivamente?",
      viewSnapshot: "Ver cena",
      viewCrop: "Ver rosto",
      zoomHint: "Clique para ampliar",
      unknown: "Desconhecido",
      guess: "Palpite",
      sharpness: "Nitidez",
      stillness: "Estabilidade",
      stillnessHint:
        "Estabilidade real medida em 3 quadros consecutivos (antes, durante e depois da captura)",
      size: "Tamanho",
      frontal: "Frontal",
      assignedToast: "Rosto atribuído e índice atualizado.",
      discardedToast: "Rosto descartado.",
      bulkDiscardedToast: "{count} rosto(s) descartado(s).",
      bulkDiscardPartialToast:
        "{discarded} rosto(s) descartado(s), {failed} falharam.",
      bulkDiscardFailedToast: "Falha ao descartar {failed} rosto(s).",
      deletedToast: "Rosto removido.",
      needPerson: "Selecione uma pessoa para atribuir.",
      needNewName: "Informe o nome da nova pessoa.",
      prevPage: "Anterior",
      nextPage: "Próxima",
      pageRange: "{start}–{end} de {total}",
    },
    people: {
      heading: "Pessoas Cadastradas",
      addPerson: "Nova Pessoa",
      namePlaceholder: "Nome (ex.: Maxuel)",
      linkEntity: "Vincular entidade person.*",
      noLink: "Sem vínculo",
      create: "Criar pessoa",
      edit: "Editar",
      save: "Salvar",
      cancel: "Cancelar",
      delete: "Excluir",
      confirmDeleteInline: "Confirmar exclusão?",
      samplesCount: "{count} amostra(s)",
      showSamples: "Ver amostras",
      hideSamples: "Ocultar amostras",
      noSamples: "Nenhuma amostra cadastrada ainda.",
      uploadPhoto: "Enviar foto",
      takeSelfie: "Tirar selfie",
      uploading: "Validando foto…",
      uploadTip:
        "Dica: use uma foto com o rosto o mais parado possível, bem iluminado, sem borrão e olhando de frente para a câmera (ideal: 3 a 5 amostras variadas).",
      trainCamera: "Treinar pela câmera",
      selectCamera: "Selecione uma câmera…",
      captureNow: "Capturar agora",
      capturing: "Capturando melhor quadro… fique parado olhando para a câmera",
      deleteSample: "Remover amostra",
      confirmDeleteSample: "Remover?",
      createdToast: "Pessoa criada com sucesso.",
      updatedToast: "Pessoa atualizada.",
      deletedToast: "Pessoa removida.",
      sampleUploadedToast: "Foto validada e adicionada ao treino!",
      sampleCapturedToast: "Amostra capturada pela câmera e adicionada!",
      sampleDeletedToast: "Amostra removida e índice recalculado.",
      empty: "Nenhuma pessoa cadastrada ainda. Crie a primeira acima.",
      needName: "Informe o nome da pessoa.",
      needCamera: "Selecione uma câmera para capturar.",
      source: {
        camera: "Câmera",
        upload: "Upload",
        review: "Triagem",
        frigate: "Frigate",
      },
    },
    cameras: {
      heading: "Câmeras Monitoradas",
      empty: "Nenhuma câmera configurada na integração.",
      addCamera: "Adicionar câmera",
      addCameraTitle: "Nova Câmera",
      cameraName: "Nome da câmera",
      cameraNamePlaceholder: "Ex.: Recepção",
      sourceType: "Origem do vídeo",
      sourceRtsp: "RTSP",
      sourceHaCamera: "Câmera do HA",
      detectUrl: "URL RTSP de detecção (sub-stream)",
      detectUrlPlaceholder:
        "rtsp://usuario:{HA_VISION_NVR_PASSWORD}@192.168.1.10:554/stream2",
      recordUrl: "URL RTSP de alta resolução / rostos (opcional)",
      recordUrlPlaceholder:
        "rtsp://usuario:{HA_VISION_NVR_PASSWORD}@192.168.1.10:554/stream1",
      rtspSecretTip:
        "Dica: você pode usar placeholders como {HA_VISION_NVR_PASSWORD} na URL para manter senhas apenas nas variáveis de ambiente do motor.",
      haCameraEntity: "Entidade camera.* do Home Assistant",
      selectHaCamera: "Selecione uma câmera do HA…",
      noHaCameras: "Nenhuma entidade camera.* encontrada — digite manualmente abaixo.",
      haCameraManualPlaceholder: "Ex.: camera.portao_frente",
      fpsLabel: "FPS de detecção",
      faceFpsLabel: "FPS facial",
      submitAddCamera: "Salvar câmera",
      addingCamera: "Adicionando…",
      cameraAddedToast: "Câmera adicionada! Sincronizando com o motor…",
      needCameraName: "Informe o nome da câmera.",
      needDetectUrl: "Informe a URL RTSP de detecção.",
      needHaCameraEntity: "Selecione ou informe uma entidade camera.* válida.",
      occupied: "Pessoa presente",
      clear: "Livre",
      peopleCount: "{count} pessoa(s)",
      lastFace: "Último rosto",
      noneYet: "Nenhum ainda",
      detectionEnabled: "Detecção contínua",
      whoIsThere: "Quem é?",
      identifying: "Identificando…",
      latestPerson: "Última pessoa",
      latestFace: "Último rosto",
      liveSnapshot: "Ao vivo",
      refreshSnapshot: "Atualizar imagem ao vivo",
      offlineNoPreview: "Câmera offline",
      noImage: "Sem captura",
      identifyNoResults: "Nenhum rosto nítido detectado durante a captura.",
      identifyResultsTitle: "Resultado da identificação",
      status: {
        online: "Online",
        offline: "Offline",
        starting: "Iniciando",
        disabled: "Desativada",
        error: "Erro",
        unknown: "Desconhecido",
      },
      toggleSuccess: "Detecção da câmera atualizada.",
    },
    settings: {
      heading: "Motor & Limiares de Qualidade",
      engineHealth: "Saúde do Motor (ha-vision-engine)",
      status: "Conexão",
      version: "Versão",
      device: "Dispositivo IA",
      modelsLoaded: "Modelos carregados",
      yes: "Sim",
      no: "Não",
      camerasCount: "Câmeras ativas",
      personsCount: "Pessoas cadastradas",
      thresholds: "Limiares Ativos",
      recognitionThreshold: "Limiar de reconhecimento",
      reviewMargin: "Margem para triagem",
      minFaceSize: "Tamanho mínimo do rosto",
      minSharpness: "Nitidez mínima (Laplaciano)",
      maxMotion: "Movimento máximo (estabilidade)",
      maxYaw: "Rotação lateral máxima (yaw)",
      maxPitch: "Inclinação vertical máxima (pitch)",
      maxRoll: "Inclinação máxima (roll)",
      minDetScore: "Confiança mínima de detecção",
      bestShotWindow: "Janela de melhor quadro (best-shot)",
      cooldown: "Cooldown de reconhecimento",
      retention: "Retenção da triagem",
      days: "dias",
      faces: "rostos",
      qualityExplainerTitle:
        'Como funciona o filtro "rosto o mais parado possível"',
      qualityExplainerBody:
        "Durante a janela best-shot, o motor exige estabilidade real em 3 quadros consecutivos (parado antes, durante e depois do frame escolhido), valida a nitidez na região interna do rosto e olhos e descarta rostos pequenos, de lado (yaw), tortos (roll) ou olhando muito para baixo/cima (pitch). Apenas o quadro mais nítido e realmente parado é usado para reconhecimento ou enviado para a fila de triagem.",
      manageIntegration: "Configurar câmeras e limiares no Home Assistant",
      manageIntegrationHint:
        "Adicione câmeras, ajuste FPS, histerese de presença e limiares diretamente nas opções nativas da integração.",
      openOptionsBtn: "Abrir Integração HA Vision",
    },
    errors: {
      no_face:
        "Nenhum rosto foi encontrado na foto. Aproxime o rosto e use boa iluminação frontal.",
      multiple_faces:
        "Mais de um rosto foi detectado na foto. Envie uma foto com apenas uma pessoa.",
      blurry:
        "A foto está borrada. Mantenha a câmera e o rosto bem parados e tente novamente.",
      too_small:
        "O rosto está muito pequeno na imagem. Aproxime-se da câmera ou use maior resolução.",
      not_frontal:
        "O rosto está muito de lado ou inclinado. Olhe de frente para a câmera.",
      low_confidence:
        "Baixa confiança na detecção do rosto. Melhore a iluminação e evite sombras ou contraluz.",
      invalid_image:
        "Não foi possível ler o arquivo de imagem. Envie uma foto JPG, PNG ou WebP válida.",
      already_assigned:
        "Este rosto já foi atribuído anteriormente. A lista foi atualizada.",
      http_409:
        "Este rosto já foi atribuído ou modificado. Atualize a lista e tente novamente.",
      duplicate_camera: "Já existe uma câmera configurada com este nome.",
      invalid_source_type: "Tipo de origem da câmera inválido.",
      invalid_camera_entity:
        "Informe uma entidade de câmera válida iniciada por camera.",
      missing_detect_url: "Informe a URL RTSP de detecção.",
      missing_camera_entity: "Selecione uma entidade camera.* do Home Assistant.",
      engine_unavailable:
        "Não foi possível conectar ao motor HA Vision no momento.",
      file_too_large: "Arquivo muito grande (limite máximo de 10 MB).",
      generic: "Ocorreu um erro ao comunicar com o HA Vision.",
    },
  },
  en: {
    title: "HA Vision",
    subtitle: "Local Person Detection & Face Recognition",
    connected: "Connected",
    disconnected: "Disconnected",
    disconnectedBanner:
      "HA Vision engine is disconnected. Displayed data may be stale.",
    reconnectRefresh: "Reconnect / Refresh",
    pendingUpdates: "New updates available",
    applyUpdates: "Refresh",
    refresh: "Refresh",
    loading: "Loading…",
    noEntry: "No HA Vision integration configured or loaded.",
    openIntegrations: "Open Integration Settings",
    close: "Close",
    confirm: "Confirm",
    cancel: "Cancel",
    tabs: {
      review: "Review",
      people: "People",
      cameras: "Cameras",
      settings: "Settings",
    },
    review: {
      heading: "Face Review Queue",
      empty: "No faces pending review right now.",
      emptyFiltered: "No faces found for this filter.",
      filterPending: "Pending",
      filterAssigned: "Assigned",
      filterDiscarded: "Discarded",
      selectAll: "Select all",
      clearSelection: "Clear selection",
      bulkDiscard: "Discard selected",
      confirmAs: "Confirm",
      assignTo: "Assign",
      selectPerson: "Choose person…",
      newPersonPlaceholder: "New person name…",
      createAndAssign: "Create & assign",
      discard: "Discard",
      deletePermanently: "Delete",
      confirmDeleteFace: "Delete permanently?",
      viewSnapshot: "Snapshot",
      viewCrop: "Face crop",
      zoomHint: "Click to zoom",
      unknown: "Unknown",
      guess: "Best guess",
      sharpness: "Sharpness",
      stillness: "Stillness",
      stillnessHint:
        "True stillness measured across 3 consecutive frames (before, during, and after capture)",
      size: "Size",
      frontal: "Frontal",
      assignedToast: "Face assigned and recognition index updated.",
      discardedToast: "Face discarded.",
      bulkDiscardedToast: "Discarded {count} face(s).",
      bulkDiscardPartialToast: "Discarded {discarded} face(s), {failed} failed.",
      bulkDiscardFailedToast: "Failed to discard {failed} face(s).",
      deletedToast: "Face deleted.",
      needPerson: "Please select a person to assign.",
      needNewName: "Please enter a name for the new person.",
      prevPage: "Previous",
      nextPage: "Next",
      pageRange: "{start}–{end} of {total}",
    },
    people: {
      heading: "Registered People",
      addPerson: "Add Person",
      namePlaceholder: "Name (e.g. Alex)",
      linkEntity: "Link person.* entity",
      noLink: "Not linked",
      create: "Create person",
      edit: "Edit",
      save: "Save",
      cancel: "Cancel",
      delete: "Delete",
      confirmDeleteInline: "Confirm delete?",
      samplesCount: "{count} sample(s)",
      showSamples: "Samples",
      hideSamples: "Hide samples",
      noSamples: "No samples enrolled yet.",
      uploadPhoto: "Upload photo",
      takeSelfie: "Take selfie",
      uploading: "Validating photo…",
      uploadTip:
        "Tip: use a sharp, well-lit photo with the face still and looking straight at the camera (3–5 varied samples work best).",
      trainCamera: "Train from camera",
      selectCamera: "Select a camera…",
      captureNow: "Capture now",
      capturing: "Capturing best shot… stay still looking at the camera",
      deleteSample: "Remove sample",
      confirmDeleteSample: "Remove?",
      createdToast: "Person created.",
      updatedToast: "Person updated.",
      deletedToast: "Person deleted.",
      sampleUploadedToast: "Photo validated and added!",
      sampleCapturedToast: "Camera sample captured and added!",
      sampleDeletedToast: "Sample deleted and index refreshed.",
      empty: "No people enrolled yet. Create one above.",
      needName: "Please enter a person name.",
      needCamera: "Please select a camera first.",
      source: {
        camera: "Camera",
        upload: "Upload",
        review: "Review",
        frigate: "Frigate",
      },
    },
    cameras: {
      heading: "Monitored Cameras",
      empty: "No cameras configured in the integration.",
      addCamera: "Add camera",
      addCameraTitle: "Add Camera",
      cameraName: "Camera name",
      cameraNamePlaceholder: "e.g. Front Door",
      sourceType: "Video source",
      sourceRtsp: "RTSP",
      sourceHaCamera: "HA Camera",
      detectUrl: "Detection RTSP URL (sub-stream)",
      detectUrlPlaceholder:
        "rtsp://user:{HA_VISION_NVR_PASSWORD}@192.168.1.10:554/stream2",
      recordUrl: "High-res / face RTSP URL (optional)",
      recordUrlPlaceholder:
        "rtsp://user:{HA_VISION_NVR_PASSWORD}@192.168.1.10:554/stream1",
      rtspSecretTip:
        "Tip: you can use placeholders like {HA_VISION_NVR_PASSWORD} in URLs so secrets stay in the engine environment.",
      haCameraEntity: "Home Assistant camera.* entity",
      selectHaCamera: "Select an HA camera…",
      noHaCameras: "No camera.* entities found — enter an entity ID below.",
      haCameraManualPlaceholder: "e.g. camera.front_door",
      fpsLabel: "Detection FPS",
      faceFpsLabel: "Face FPS",
      submitAddCamera: "Save camera",
      addingCamera: "Adding…",
      cameraAddedToast: "Camera added! Syncing with the engine…",
      needCameraName: "Please enter a camera name.",
      needDetectUrl: "Please enter the detection RTSP URL.",
      needHaCameraEntity: "Please select or enter a valid camera.* entity.",
      occupied: "Person detected",
      clear: "Clear",
      peopleCount: "{count} person(s)",
      lastFace: "Last face",
      noneYet: "None yet",
      detectionEnabled: "Continuous detection",
      whoIsThere: "Who is there?",
      identifying: "Identifying…",
      latestPerson: "Latest person",
      latestFace: "Latest face",
      liveSnapshot: "Live",
      refreshSnapshot: "Refresh live snapshot",
      offlineNoPreview: "Camera offline",
      noImage: "No capture",
      identifyNoResults: "No clear face detected during capture.",
      identifyResultsTitle: "Identification results",
      status: {
        online: "Online",
        offline: "Offline",
        starting: "Starting",
        disabled: "Disabled",
        error: "Error",
        unknown: "Unknown",
      },
      toggleSuccess: "Camera detection updated.",
    },
    settings: {
      heading: "Engine & Quality Thresholds",
      engineHealth: "Engine Health (ha-vision-engine)",
      status: "Connection",
      version: "Version",
      device: "AI Device",
      modelsLoaded: "Models loaded",
      yes: "Yes",
      no: "No",
      camerasCount: "Active cameras",
      personsCount: "Enrolled people",
      thresholds: "Active Thresholds",
      recognitionThreshold: "Recognition threshold",
      reviewMargin: "Review margin",
      minFaceSize: "Min face size",
      minSharpness: "Min sharpness (Laplacian)",
      maxMotion: "Max motion (stillness)",
      maxYaw: "Max yaw",
      maxPitch: "Max vertical tilt (pitch)",
      maxRoll: "Max roll",
      minDetScore: "Min detection score",
      bestShotWindow: "Best-shot window",
      cooldown: "Recognition cooldown",
      retention: "Review retention",
      days: "days",
      faces: "faces",
      qualityExplainerTitle: "How the stillness & quality gates work",
      qualityExplainerBody:
        "During the best-shot window, the engine requires true 3-frame bracketed stillness (still before, during, and after the chosen frame), validates inner-face and eye-region sharpness, and filters out small, turned (yaw), tilted (roll), or looking-down/up (pitch) faces. Only the sharpest, truly still frame is used for recognition or sent to the review queue.",
      manageIntegration: "Configure cameras & thresholds in Home Assistant",
      manageIntegrationHint:
        "Add/edit cameras, FPS, occupancy hysteresis, and thresholds natively via the integration's Options Flow.",
      openOptionsBtn: "Open HA Vision Integration",
    },
    errors: {
      no_face:
        "No face was detected in the photo. Move closer and ensure even front lighting.",
      multiple_faces:
        "Multiple faces were detected. Upload a photo with only one person.",
      blurry:
        "The photo is too blurry. Keep the camera and face steady and try again.",
      too_small:
        "The face is too small in the image. Move closer or use a higher-resolution photo.",
      not_frontal:
        "The face angle is too turned or tilted. Look straight at the camera.",
      low_confidence:
        "Face detection confidence was too low. Improve lighting and avoid backlighting.",
      invalid_image:
        "Could not read the uploaded image. Please use a valid JPG, PNG, or WebP photo.",
      already_assigned:
        "This face was already assigned. The queue has been refreshed.",
      http_409:
        "This face was already assigned or modified. Refresh and try again.",
      duplicate_camera: "A camera with this name already exists.",
      invalid_source_type: "Invalid camera source type.",
      invalid_camera_entity:
        "Please enter a valid camera entity starting with camera.",
      missing_detect_url: "Please provide the detection RTSP URL.",
      missing_camera_entity: "Please select a Home Assistant camera.* entity.",
      engine_unavailable: "Unable to reach the HA Vision engine right now.",
      file_too_large: "File is too large (10 MB maximum).",
      generic: "An error occurred while communicating with HA Vision.",
    },
  },
};

function escapeHtml(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatPercent(val) {
  if (typeof val !== "number" || Number.isNaN(val)) return "—";
  const pct = val <= 1 ? val * 100 : val;
  return `${Math.round(pct)}%`;
}

function formatNumber(val, digits = 0) {
  if (typeof val !== "number" || Number.isNaN(val)) return "—";
  return val.toFixed(digits);
}

const SIGNED_URL_CACHE_TTL_MS = 10 * 60 * 1000;
const VISIBILITY_REFRESH_THRESHOLD_MS = 9 * 60 * 1000;
const IMAGE_ERROR_REFRESH_THROTTLE_MS = 10 * 1000;
const LIVE_SNAPSHOT_INTERVAL_MS = 10 * 1000;
const FACES_PAGE_SIZE = 60;
const INLINE_CONFIRM_TTL_MS = 8 * 1000;

class HaVisionPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._hass = null;
    this._narrow = false;
    this._panel = null;
    this._route = null;

    this._activeTab = "review";
    this._loading = true;
    this._entryId = null;
    this._connected = false;
    this._health = null;
    this._settings = null;
    this._cameras = [];
    this._persons = [];
    this._haPersons = [];

    // Review state
    this._faceStatusFilter = "pending";
    this._faces = [];
    this._facesTotal = 0;
    this._pendingFacesTotal = 0;
    this._facesLimit = FACES_PAGE_SIZE;
    this._facesOffset = 0;
    this._selectedFaces = new Set();
    this._snapshotVisible = new Set();

    // People state
    this._expandedPeople = new Set();
    this._samplesByPerson = {};
    this._editingPersonId = null;
    this._trainCameraPersonId = null;
    this._uploadingPersonId = null;
    this._capturingPersonId = null;

    // Camera state & flicker-free image caches
    this._showAddCameraForm = false;
    this._addCameraSourceType = "rtsp";
    this._addCameraDraft = {};
    this._identifyingCameras = new Set();
    this._identifyResults = {};
    this._imgUrlCache = new Map();
    this._liveSnapshotBlobUrls = new Map();
    this._refreshingSnapshots = new Set();
    this._liveSnapshotTimer = null;

    // Non-destructive UX state (deferred updates, busy locks, inline confirm, lightbox)
    this._hasPendingUpdate = false;
    this._busyActions = new Set();
    this._confirmKey = null;
    this._confirmTimer = null;
    this._lightbox = null;

    // Expired signed-URL recovery
    this._hiddenSince = null;
    this._lastImageErrorRefreshAt = 0;
    this._recoveringUrls = false;

    // Feedback toast
    this._toast = null;
    this._toastTimer = null;

    // Live WS subscription
    this._unsubscribe = null;
    this._subscribedEntryId = null;
    this._refreshTimer = null;
    this._pendingEvents = new Set();
    this._lastSettingsSignature = null;
    this._initialized = false;

    this._onVisibilityChange = () => this._handleVisibilityChange();
    this._onKeyDown = (ev) => this._handleKeyDown(ev);
  }

  set hass(hass) {
    const firstHass = !this._hass && Boolean(hass);
    this._hass = hass;
    if (firstHass && this.isConnected) {
      this._bootstrap();
    }
  }

  get hass() {
    return this._hass;
  }

  set narrow(value) {
    const next = Boolean(value);
    if (this._narrow !== next) {
      this._narrow = next;
      this._render();
    }
  }

  get narrow() {
    return this._narrow;
  }

  set panel(value) {
    this._panel = value;
  }

  set route(value) {
    this._route = value;
  }

  connectedCallback() {
    document.addEventListener("visibilitychange", this._onVisibilityChange);
    window.addEventListener("keydown", this._onKeyDown);
    this._render();
    if (this._hass && !this._initialized) {
      this._bootstrap();
    } else if (this._hass && this._entryId && !this._unsubscribe) {
      this._ensureSubscription();
    }
    this._syncLiveSnapshotTimer();
  }

  disconnectedCallback() {
    document.removeEventListener("visibilitychange", this._onVisibilityChange);
    window.removeEventListener("keydown", this._onKeyDown);
    this._stopLiveSnapshotTimer();
    this._revokeAllLiveSnapshotBlobUrls();
    this._cleanupSubscription();
    if (this._refreshTimer) {
      clearTimeout(this._refreshTimer);
      this._refreshTimer = null;
    }
    this._pendingEvents.clear();
    if (this._toastTimer) {
      clearTimeout(this._toastTimer);
      this._toastTimer = null;
    }
    if (this._confirmTimer) {
      clearTimeout(this._confirmTimer);
      this._confirmTimer = null;
    }
  }

  get _lang() {
    const lang = (this._hass?.language || navigator.language || "en").toLowerCase();
    return lang.startsWith("pt") ? "pt" : "en";
  }

  get _t() {
    return TRANSLATIONS[this._lang];
  }

  _formatTime(ts) {
    if (!ts) return "—";
    try {
      const date = typeof ts === "number" ? new Date(ts * 1000) : new Date(ts);
      if (Number.isNaN(date.getTime())) return "—";
      return new Intl.DateTimeFormat(this._lang === "pt" ? "pt-BR" : "en-US", {
        day: "2-digit",
        month: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      }).format(date);
    } catch {
      return String(ts);
    }
  }

  _formatTemplate(template, vars = {}) {
    let out = template;
    for (const [k, v] of Object.entries(vars)) {
      out = out.replaceAll(`{${k}}`, String(v));
    }
    return out;
  }

  _errorMessage(err, fallbackReason = null) {
    const candidates = [fallbackReason, err?.reason, err?.code];
    for (const key of candidates) {
      if (key && this._t.errors[key]) {
        return this._t.errors[key];
      }
    }
    const rawMsg =
      typeof err === "string"
        ? err
        : err?.message || err?.error || "";
    if (/already[\s_]?assigned/i.test(rawMsg)) {
      return this._t.errors.already_assigned;
    }
    if (/invalid[\s_]?image/i.test(rawMsg)) {
      return this._t.errors.invalid_image;
    }
    return rawMsg || this._t.errors.generic;
  }

  _showToast(message, kind = "info") {
    this._toast = { message, kind };
    if (this._toastTimer) clearTimeout(this._toastTimer);
    this._toastTimer = setTimeout(() => {
      this._toast = null;
      this._renderToast();
    }, 5500);
    this._renderToast();
  }

  _renderToast() {
    const host = this.shadowRoot?.getElementById("toast-host");
    if (!host) return;
    if (!this._toast) {
      host.innerHTML = "";
      return;
    }
    host.innerHTML = `<div class="toast ${escapeHtml(
      this._toast.kind
    )}" role="status">${escapeHtml(this._toast.message)}</div>`;
  }

  // ---- Non-Destructive Background Update Guard ----

  _isUserInteracting() {
    const root = this.shadowRoot;
    if (!root) return false;
    if (this._lightbox || this._editingPersonId || this._showAddCameraForm || this._confirmKey) {
      return true;
    }
    const active = root.activeElement;
    if (active) {
      const tag = active.tagName;
      if (tag === "SELECT" || tag === "TEXTAREA") return true;
      if (tag === "INPUT") {
        const type = (active.getAttribute("type") || "text").toLowerCase();
        if (type !== "checkbox" && type !== "radio" && type !== "button" && type !== "submit") {
          return true;
        }
      }
    }
    for (const input of root.querySelectorAll(".new-person-input")) {
      if (input.value && input.value.trim().length > 0) return true;
    }
    for (const sel of root.querySelectorAll(".assign-select")) {
      if (sel.value) return true;
    }
    const createName = root.querySelector('#create-person-form input[name="name"]');
    if (createName && createName.value && createName.value.trim().length > 0) {
      return true;
    }
    return false;
  }

  _requestBackgroundRender() {
    if (this._isUserInteracting()) {
      this._hasPendingUpdate = true;
      this._renderUpdateBanner();
      this._patchHeaderAndTabsDom();
      this._renderConnBanner();
      return;
    }
    this._hasPendingUpdate = false;
    this._render();
  }

  _renderUpdateBanner() {
    const host = this.shadowRoot?.getElementById("update-banner-host");
    if (!host) return;
    if (!this._hasPendingUpdate) {
      host.innerHTML = "";
      return;
    }
    const t = this._t;
    host.innerHTML = `
      <div class="update-pill" role="status">
        <span>${escapeHtml(t.pendingUpdates)}</span>
        <button type="button" class="btn btn-primary btn-sm" data-action="apply-pending-updates">${escapeHtml(
          t.applyUpdates
        )}</button>
      </div>
    `;
    const btn = host.querySelector('[data-action="apply-pending-updates"]');
    if (btn) {
      btn.addEventListener("click", () => {
        this._hasPendingUpdate = false;
        this._render();
      });
    }
  }

  _renderConnBanner() {
    const host = this.shadowRoot?.getElementById("conn-banner-host");
    if (!host) return;
    if (!this._entryId || this._connected || this._loading) {
      host.innerHTML = "";
      return;
    }
    const t = this._t;
    host.innerHTML = `
      <div class="conn-banner" role="alert">
        <span>${escapeHtml(t.disconnectedBanner)}</span>
        <button type="button" class="btn btn-sm" data-action="reconnect-refresh">${escapeHtml(
          t.reconnectRefresh
        )}</button>
      </div>
    `;
    const btn = host.querySelector('[data-action="reconnect-refresh"]');
    if (btn) {
      btn.addEventListener("click", async () => {
        await this._loadAll();
      });
    }
  }

  // ---- Busy Action Locks (Double-Submit Prevention) ----

  async _withBusy(key, fn) {
    if (this._busyActions.has(key)) return false;
    this._busyActions.add(key);
    this._syncBusyButtonsDom();
    try {
      return await fn();
    } finally {
      this._busyActions.delete(key);
      this._syncBusyButtonsDom();
    }
  }

  _syncBusyButtonsDom() {
    const root = this.shadowRoot;
    if (!root) return;
    root.querySelectorAll("[data-busy-key]").forEach((el) => {
      const key = el.dataset.busyKey;
      const staticDisabled = el.dataset.staticDisabled === "true";
      const busy = this._busyActions.has(key);
      el.disabled = staticDisabled || busy;
      el.classList.toggle("is-busy", busy);
    });
  }

  // ---- Inline Confirmation (Non-Blocking, Zero window.confirm) ----

  _setConfirmKey(key) {
    if (this._confirmTimer) {
      clearTimeout(this._confirmTimer);
      this._confirmTimer = null;
    }
    this._confirmKey = key;
    if (key) {
      this._confirmTimer = setTimeout(() => {
        if (this._confirmKey === key) {
          this._confirmKey = null;
          this._confirmTimer = null;
          this._render();
        }
      }, INLINE_CONFIRM_TTL_MS);
    }
    this._render();
  }

  // ---- Photo Lightbox / Zoom Modal ----

  _openLightbox(src, caption = "", subcaption = "") {
    if (!src) return;
    this._lightbox = { src, caption, subcaption };
    this._renderLightbox();
  }

  _closeLightbox() {
    if (!this._lightbox) return;
    this._lightbox = null;
    this._renderLightbox();
    if (this._hasPendingUpdate && !this._isUserInteracting()) {
      this._hasPendingUpdate = false;
      this._render();
    }
  }

  _handleKeyDown(ev) {
    if (ev.key === "Escape" && this._lightbox) {
      ev.preventDefault();
      this._closeLightbox();
    }
  }

  _renderLightbox() {
    const host = this.shadowRoot?.getElementById("lightbox-host");
    if (!host) return;
    if (!this._lightbox) {
      host.innerHTML = "";
      return;
    }
    const { src, caption, subcaption } = this._lightbox;
    host.innerHTML = `
      <div class="lightbox-backdrop" role="dialog" aria-modal="true" aria-label="${escapeHtml(
        caption || this._t.title
      )}">
        <div class="lightbox-dialog">
          <div class="lightbox-header">
            <div class="lightbox-caption">
              ${caption ? `<strong>${escapeHtml(caption)}</strong>` : ""}
              ${subcaption ? `<span class="lightbox-sub">${escapeHtml(subcaption)}</span>` : ""}
            </div>
            <button type="button" class="lightbox-close" data-action="close-lightbox" aria-label="${escapeHtml(
              this._t.close
            )}">&times;</button>
          </div>
          <div class="lightbox-body">
            <img src="${escapeHtml(src)}" alt="${escapeHtml(caption || this._t.title)}" />
          </div>
        </div>
      </div>
    `;
    const backdrop = host.querySelector(".lightbox-backdrop");
    const closeBtn = host.querySelector('[data-action="close-lightbox"]');
    if (backdrop) {
      backdrop.addEventListener("click", (ev) => {
        if (ev.target === backdrop) this._closeLightbox();
      });
    }
    if (closeBtn) {
      closeBtn.addEventListener("click", () => this._closeLightbox());
      closeBtn.focus();
    }
  }

  // ---- Stable Image URL Cache, Flicker-Free Preloader & Expired-URL Recovery ----

  _getStableCameraUrl(cameraId, kind, ts, freshUrl) {
    const cacheKey = `${cameraId}:${kind}`;
    if (!freshUrl) {
      this._imgUrlCache.delete(cacheKey);
      return null;
    }
    const now = Date.now();
    const cached = this._imgUrlCache.get(cacheKey);
    if (cached && cached.ts === ts && now < cached.expiresAt) {
      return cached.url;
    }
    this._imgUrlCache.set(cacheKey, {
      ts,
      url: freshUrl,
      expiresAt: now + SIGNED_URL_CACHE_TTL_MS,
    });
    return freshUrl;
  }

  _evictImageCacheForSlot(slot) {
    if (!slot) return;
    const card = slot.closest(".camera-card");
    const cameraId = card?.dataset.cameraId;
    const slotKind = slot.dataset.slot;
    if (cameraId && slotKind) {
      this._imgUrlCache.delete(`${cameraId}:${slotKind}`);
    }
    delete slot.dataset.currentUrl;
  }

  async _triggerExpiredUrlRecovery() {
    if (!this._entryId || !this._hass || this._recoveringUrls) return;
    const now = Date.now();
    if (now - this._lastImageErrorRefreshAt < IMAGE_ERROR_REFRESH_THROTTLE_MS) {
      return;
    }
    this._lastImageErrorRefreshAt = now;
    this._recoveringUrls = true;
    this._imgUrlCache.clear();
    try {
      const tasks = [this._fetchInfo()];
      if (this._activeTab === "review") {
        tasks.push(this._loadFaces(false));
      } else if (this._activeTab === "people" && this._expandedPeople.size > 0) {
        tasks.push(this._reloadExpandedSamples());
      }
      await Promise.all(tasks);
      this._patchHeaderAndTabsDom();
      this._renderConnBanner();
      if (this._activeTab === "cameras") {
        this._patchCamerasDom();
        this._syncLiveSnapshotTimer();
      } else if (this._activeTab === "review" || this._activeTab === "people") {
        this._requestBackgroundRender();
      }
    } finally {
      this._recoveringUrls = false;
    }
  }

  _revokeLiveSnapshotBlobUrl(cameraId) {
    const prev = this._liveSnapshotBlobUrls.get(cameraId);
    if (prev) {
      URL.revokeObjectURL(prev);
      this._liveSnapshotBlobUrls.delete(cameraId);
    }
  }

  _revokeAllLiveSnapshotBlobUrls() {
    for (const blobUrl of this._liveSnapshotBlobUrls.values()) {
      URL.revokeObjectURL(blobUrl);
    }
    this._liveSnapshotBlobUrls.clear();
  }

  _findCameraCard(cameraId) {
    const cards = this.shadowRoot?.querySelectorAll(".camera-card");
    if (!cards) return null;
    for (const card of cards) {
      if (card.dataset.cameraId === cameraId) return card;
    }
    return null;
  }

  _attachZoomClick(img, caption, subcaption = "") {
    if (!img) return;
    img.classList.add("zoomable");
    img.dataset.lightboxCaption = caption || "";
    img.dataset.lightboxSubcaption = subcaption || "";
    if (!img.dataset.zoomBound) {
      img.dataset.zoomBound = "1";
      img.addEventListener("click", (ev) => {
        ev.stopPropagation();
        this._openLightbox(
          img.currentSrc || img.src,
          img.dataset.lightboxCaption || img.alt || "",
          img.dataset.lightboxSubcaption || ""
        );
      });
    }
  }

  _syncImageSlot(slot, url, altText, emptyLabel, lightboxCaption = "") {
    if (!slot) return;
    if (!url) {
      slot.dataset.loadSeq = String((Number(slot.dataset.loadSeq) || 0) + 1);
      delete slot.dataset.currentUrl;
      const existingPlaceholder = slot.querySelector(".img-placeholder");
      if (!existingPlaceholder || slot.querySelector("img")) {
        const ph = document.createElement("div");
        ph.className = "img-placeholder";
        ph.textContent = emptyLabel;
        slot.replaceChildren(ph);
      } else if (existingPlaceholder.textContent !== emptyLabel) {
        existingPlaceholder.textContent = emptyLabel;
      }
      return;
    }

    if (slot.dataset.currentUrl === url && slot.querySelector("img")) {
      return;
    }

    const seq = String((Number(slot.dataset.loadSeq) || 0) + 1);
    slot.dataset.loadSeq = seq;
    const pre = new Image();
    pre.onload = () => {
      if (!slot.isConnected || slot.dataset.loadSeq !== seq) return;
      let img = slot.querySelector("img");
      if (!img) {
        img = document.createElement("img");
        slot.replaceChildren(img);
      }
      img.alt = altText;
      img.src = url;
      this._attachZoomClick(img, lightboxCaption || altText);
      slot.dataset.currentUrl = url;
    };
    pre.onerror = () => {
      if (!slot.isConnected || slot.dataset.loadSeq !== seq) return;
      this._evictImageCacheForSlot(slot);
      if (!slot.querySelector("img")) {
        const ph = document.createElement("div");
        ph.className = "img-placeholder";
        ph.textContent = emptyLabel;
        slot.replaceChildren(ph);
      }
      if (url.includes("/api/ha_vision/image/")) {
        this._triggerExpiredUrlRecovery();
      }
    };
    pre.src = url;
  }

  async _handleVisibilityChange() {
    if (document.visibilityState === "hidden") {
      this._hiddenSince = Date.now();
      this._stopLiveSnapshotTimer();
      return;
    }
    const hiddenMs = this._hiddenSince ? Date.now() - this._hiddenSince : 0;
    this._hiddenSince = null;
    this._syncLiveSnapshotTimer();

    if (hiddenMs > VISIBILITY_REFRESH_THRESHOLD_MS && this._entryId && this._hass) {
      this._imgUrlCache.clear();
      if (!this._unsubscribe) {
        await this._ensureSubscription();
      }
      const tasks = [this._fetchInfo()];
      if (this._activeTab === "review") {
        tasks.push(this._loadFaces(false));
      } else {
        tasks.push(this._refreshPendingFacesCount());
      }
      if (this._expandedPeople.size > 0) {
        tasks.push(this._reloadExpandedSamples());
      }
      await Promise.all(tasks);
      this._patchHeaderAndTabsDom();
      this._renderConnBanner();
      if (this._activeTab === "cameras") {
        this._patchCamerasDom();
        this._refreshAllOnlineLiveSnapshots();
      } else {
        this._requestBackgroundRender();
      }
    } else if (this._activeTab === "cameras") {
      this._refreshAllOnlineLiveSnapshots();
    }
  }

  _syncLiveSnapshotTimer() {
    const shouldRun =
      this.isConnected &&
      this._activeTab === "cameras" &&
      Boolean(this._entryId) &&
      document.visibilityState === "visible";

    if (!shouldRun) {
      this._stopLiveSnapshotTimer();
      return;
    }
    if (this._liveSnapshotTimer) return;
    this._liveSnapshotTimer = setInterval(() => {
      if (
        !this.isConnected ||
        this._activeTab !== "cameras" ||
        document.visibilityState !== "visible"
      ) {
        this._stopLiveSnapshotTimer();
        return;
      }
      this._refreshAllOnlineLiveSnapshots();
    }, LIVE_SNAPSHOT_INTERVAL_MS);
  }

  _stopLiveSnapshotTimer() {
    if (this._liveSnapshotTimer) {
      clearInterval(this._liveSnapshotTimer);
      this._liveSnapshotTimer = null;
    }
  }

  _refreshAllOnlineLiveSnapshots() {
    for (const cam of this._cameras) {
      if (cam.status === "online" && cam.snapshot_url) {
        this._refreshCameraLiveSnapshot(cam.id);
      }
    }
  }

  async _refreshCameraLiveSnapshot(cameraId) {
    if (
      !this.isConnected ||
      this._activeTab !== "cameras" ||
      !this._entryId ||
      !this._hass
    ) {
      return;
    }
    if (this._refreshingSnapshots.has(cameraId)) return;

    const cam = this._cameras.find((c) => c.id === cameraId);
    if (!cam || !cam.snapshot_url) return;

    const card = this._findCameraCard(cameraId);
    const slot = card?.querySelector('[data-slot="snapshot"]');
    if (!slot) return;

    const refreshBtn = card.querySelector('[data-action="refresh-snapshot"]');
    this._refreshingSnapshots.add(cameraId);
    if (refreshBtn) {
      refreshBtn.classList.add("spinning");
      refreshBtn.disabled = true;
    }

    try {
      let nextUrl = null;
      let isBlob = false;
      if (typeof this._hass.fetchWithAuth === "function") {
        const path = `/api/ha_vision/image/${encodeURIComponent(
          this._entryId
        )}/camera_snapshot/${encodeURIComponent(cameraId)}?t=${Date.now()}`;
        const resp = await this._hass.fetchWithAuth(path, { cache: "no-store" });
        if (!resp.ok) return;
        const blob = await resp.blob();
        nextUrl = URL.createObjectURL(blob);
        isBlob = true;
      } else {
        nextUrl = cam.snapshot_url;
      }

      const seq = String((Number(slot.dataset.loadSeq) || 0) + 1);
      slot.dataset.loadSeq = seq;
      await new Promise((resolve) => {
        const pre = new Image();
        pre.onload = () => {
          if (
            slot.isConnected &&
            this._activeTab === "cameras" &&
            slot.dataset.loadSeq === seq
          ) {
            let img = slot.querySelector("img");
            if (!img) {
              img = document.createElement("img");
              img.alt = this._t.cameras.liveSnapshot;
              slot.replaceChildren(img);
            }
            img.src = nextUrl;
            this._attachZoomClick(
              img,
              `${cam.name} — ${this._t.cameras.liveSnapshot}`
            );
            slot.dataset.currentUrl = nextUrl;
            if (isBlob) {
              const prevBlob = this._liveSnapshotBlobUrls.get(cameraId);
              if (prevBlob && prevBlob !== nextUrl) {
                URL.revokeObjectURL(prevBlob);
              }
              this._liveSnapshotBlobUrls.set(cameraId, nextUrl);
            }
          } else if (isBlob) {
            URL.revokeObjectURL(nextUrl);
          }
          resolve();
        };
        pre.onerror = () => {
          if (isBlob) URL.revokeObjectURL(nextUrl);
          resolve();
        };
        pre.src = nextUrl;
      });
    } catch {
      // Transient live snapshot failure; keep currently displayed frame untouched.
    } finally {
      this._refreshingSnapshots.delete(cameraId);
      if (refreshBtn && refreshBtn.isConnected) {
        refreshBtn.classList.remove("spinning");
        const latestCam = this._cameras.find((c) => c.id === cameraId);
        refreshBtn.disabled = !latestCam?.snapshot_url;
      }
    }
  }

  async _bootstrap() {
    this._initialized = true;
    await this._loadAll();
  }

  async _callWS(payload) {
    if (!this._hass?.callWS) {
      throw new Error("Home Assistant WebSocket unavailable");
    }
    const msg = { ...payload };
    if (this._entryId && !msg.entry_id) {
      msg.entry_id = this._entryId;
    }
    return this._hass.callWS(msg);
  }

  async _loadAll() {
    if (!this._hass) return;
    this._loading = true;
    this._hasPendingUpdate = false;
    this._render();
    try {
      const info = await this._hass.callWS({ type: "ha_vision/info" });
      this._applyInfoPayload(info);
      if (this._entryId) {
        const tasks = [this._loadFaces(false), this._reloadExpandedSamples()];
        if (this._faceStatusFilter !== "pending") {
          tasks.push(this._refreshPendingFacesCount());
        }
        await Promise.all(tasks);
      }
    } catch (err) {
      this._entryId = null;
      this._connected = false;
      this._showToast(this._errorMessage(err), "error");
    } finally {
      this._loading = false;
      if (this._entryId && !this._unsubscribe) {
        await this._ensureSubscription();
      }
      this._render();
      this._syncLiveSnapshotTimer();
    }
  }

  _applyInfoPayload(info) {
    this._entryId = info.entry_id || this._entryId;
    this._connected = Boolean(info.connected);
    this._health = info.health || null;
    this._settings = info.settings || null;
    this._cameras = Array.isArray(info.cameras) ? info.cameras : [];
    this._persons = Array.isArray(info.persons) ? info.persons : [];
    this._haPersons = Array.isArray(info.ha_persons) ? info.ha_persons : [];
  }

  _upsertCameraState(camObj) {
    if (!camObj || !camObj.id) return false;
    const idx = this._cameras.findIndex((c) => c.id === camObj.id);
    if (idx >= 0) {
      this._cameras = [
        ...this._cameras.slice(0, idx),
        camObj,
        ...this._cameras.slice(idx + 1),
      ];
      return true;
    }
    this._cameras = [...this._cameras, camObj];
    return true;
  }

  async _fetchInfo() {
    if (!this._hass) return false;
    try {
      const info = await this._callWS({ type: "ha_vision/info" });
      this._applyInfoPayload(info);
      return true;
    } catch {
      // Transient refresh error; keep current UI state.
      return false;
    }
  }

  async _refreshInfoOnly({ patchIfCameras = false, background = false } = {}) {
    const ok = await this._fetchInfo();
    if (!ok) return;
    if (patchIfCameras && this._activeTab === "cameras") {
      this._patchHeaderAndTabsDom();
      this._renderConnBanner();
      this._patchCamerasDom();
      this._syncLiveSnapshotTimer();
      return;
    }
    if (background) {
      this._requestBackgroundRender();
    } else {
      this._hasPendingUpdate = false;
      this._render();
    }
    this._syncLiveSnapshotTimer();
  }

  async _refreshPendingFacesCount() {
    if (!this._entryId) return;
    try {
      const res = await this._callWS({
        type: "ha_vision/faces/list",
        status: "pending",
        limit: 1,
        offset: 0,
      });
      if (typeof res.total === "number") {
        this._pendingFacesTotal = res.total;
      }
    } catch {
      // Non-critical badge refresh failure.
    }
  }

  async _loadFaces(renderAfter = true, { background = false } = {}) {
    if (!this._entryId) return;
    try {
      let res = await this._callWS({
        type: "ha_vision/faces/list",
        status: this._faceStatusFilter,
        limit: this._facesLimit,
        offset: this._facesOffset,
      });
      let items = Array.isArray(res.items) ? res.items : [];
      let total = typeof res.total === "number" ? res.total : items.length;

      // If current page became empty after deletions/discards, clamp to last valid page
      if (this._facesOffset > 0 && items.length === 0 && total > 0) {
        this._facesOffset =
          Math.floor((total - 1) / this._facesLimit) * this._facesLimit;
        res = await this._callWS({
          type: "ha_vision/faces/list",
          status: this._faceStatusFilter,
          limit: this._facesLimit,
          offset: this._facesOffset,
        });
        items = Array.isArray(res.items) ? res.items : [];
        total = typeof res.total === "number" ? res.total : items.length;
      }

      this._faces = items;
      this._facesTotal = total;
      if (this._faceStatusFilter === "pending") {
        this._pendingFacesTotal = total;
      }

      const validIds = new Set(this._faces.map((f) => f.id));
      for (const id of Array.from(this._selectedFaces)) {
        if (!validIds.has(id)) this._selectedFaces.delete(id);
      }
    } catch (err) {
      this._showToast(this._errorMessage(err), "error");
    }
    if (renderAfter) {
      if (background) {
        this._requestBackgroundRender();
      } else {
        this._hasPendingUpdate = false;
        this._render();
      }
    }
  }

  async _loadSamples(personId, renderAfter = true) {
    if (!this._entryId || !personId) return;
    try {
      const res = await this._callWS({
        type: "ha_vision/samples/list",
        person_id: personId,
      });
      this._samplesByPerson[personId] = Array.isArray(res.samples)
        ? res.samples
        : [];
    } catch (err) {
      this._showToast(this._errorMessage(err), "error");
    }
    if (renderAfter) {
      this._hasPendingUpdate = false;
      this._render();
    }
  }

  async _reloadExpandedSamples() {
    const tasks = Array.from(this._expandedPeople).map((pid) =>
      this._loadSamples(pid, false)
    );
    if (tasks.length) {
      await Promise.all(tasks);
    }
  }

  async _ensureSubscription() {
    if (!this._hass?.connection?.subscribeMessage || !this._entryId) return;
    if (this._unsubscribe && this._subscribedEntryId === this._entryId) return;
    this._cleanupSubscription();
    try {
      this._subscribedEntryId = this._entryId;
      this._unsubscribe = await this._hass.connection.subscribeMessage(
        (event) => this._handleLiveEvent(event),
        { type: "ha_vision/subscribe", entry_id: this._entryId }
      );
    } catch {
      this._unsubscribe = null;
      this._subscribedEntryId = null;
    }
  }

  _cleanupSubscription() {
    if (typeof this._unsubscribe === "function") {
      try {
        this._unsubscribe();
      } catch {
        // Ignore cleanup errors on already-closed connections.
      }
    }
    this._unsubscribe = null;
    this._subscribedEntryId = null;
  }

  _handleLiveEvent(event) {
    const kind = event?.event;

    // Direct pushed camera_state payload: update in-memory with ZERO extra HTTP round-trips!
    if (kind === "camera_state" && event.camera && typeof event.camera === "object") {
      this._upsertCameraState(event.camera);
      this._patchHeaderAndTabsDom();
      if (this._activeTab === "cameras") {
        this._patchCamerasDom();
        this._syncLiveSnapshotTimer();
      } else if (this._activeTab === "settings") {
        const sig = this._computeSettingsSignature();
        if (sig !== this._lastSettingsSignature) {
          this._requestBackgroundRender();
        }
      }
      return;
    }

    if (kind === "connection_changed" && typeof event.connected === "boolean") {
      this._connected = event.connected;
      this._patchHeaderAndTabsDom();
      this._renderConnBanner();
    }

    if (kind) {
      this._pendingEvents.add(kind);
    }
    if (this._refreshTimer) clearTimeout(this._refreshTimer);
    this._refreshTimer = setTimeout(async () => {
      this._refreshTimer = null;
      const events = new Set(this._pendingEvents);
      this._pendingEvents.clear();

      let infoFetched = false;
      if (
        events.has("camera_state") ||
        events.has("connection_changed") ||
        events.has("persons_changed")
      ) {
        infoFetched = await this._fetchInfo();
      }

      if (events.has("faces_changed")) {
        if (this._activeTab === "review") {
          await this._loadFaces(false);
          if (this._faceStatusFilter !== "pending") {
            await this._refreshPendingFacesCount();
          }
        } else {
          await this._refreshPendingFacesCount();
        }
      }

      this._patchHeaderAndTabsDom();
      this._renderConnBanner();

      if (events.has("camera_state") || events.has("connection_changed")) {
        if (this._activeTab === "cameras" && infoFetched) {
          this._patchCamerasDom();
          this._syncLiveSnapshotTimer();
        } else if (this._activeTab === "settings" && infoFetched) {
          const sig = this._computeSettingsSignature();
          if (sig !== this._lastSettingsSignature) {
            this._requestBackgroundRender();
          }
        }
      }

      if (events.has("persons_changed") && infoFetched) {
        if (this._activeTab === "people") {
          if (this._expandedPeople.size > 0) {
            await this._reloadExpandedSamples();
          }
          this._requestBackgroundRender();
        } else if (this._activeTab === "review") {
          this._requestBackgroundRender();
        }
      } else if (events.has("faces_changed") && this._activeTab === "review") {
        this._requestBackgroundRender();
      }
    }, 350);
  }

  _computeSettingsSignature() {
    return JSON.stringify({
      connected: this._connected,
      health: this._health,
      settings: this._settings,
      cameras: this._cameras.length,
      persons: this._persons.length,
    });
  }

  _patchHeaderAndTabsDom() {
    const root = this.shadowRoot;
    if (!root) return;
    const t = this._t;

    const connPill = root.querySelector(".conn-pill");
    if (connPill) {
      connPill.classList.toggle("ok", this._connected);
      const labelEl = connPill.querySelector('[data-role="conn-label"]');
      const nextText = this._connected ? t.connected : t.disconnected;
      if (labelEl && labelEl.textContent !== nextText) {
        labelEl.textContent = nextText;
      }
    }

    const badgeByTab = {
      review: this._pendingFacesTotal > 0 ? this._pendingFacesTotal : null,
      people: this._persons.length || null,
      cameras: this._cameras.length || null,
      settings: null,
    };
    root.querySelectorAll(".tab-btn[data-tab]").forEach((btn) => {
      const val = badgeByTab[btn.dataset.tab] ?? null;
      let countEl = btn.querySelector(".tab-count");
      if (val === null) {
        if (countEl) countEl.remove();
      } else {
        if (!countEl) {
          countEl = document.createElement("span");
          countEl.className = "tab-count";
          btn.appendChild(countEl);
        }
        const text = String(val);
        if (countEl.textContent !== text) {
          countEl.textContent = text;
        }
      }
    });
  }

  // ---- In-place Review DOM Patchers (No Shadow DOM Wipe!) ----

  _patchReviewSelectionDom() {
    const root = this.shadowRoot;
    if (!root || this._activeTab !== "review") return;
    const t = this._t.review;
    const selectedCount = this._selectedFaces.size;
    const allSelected =
      this._faces.length > 0 && selectedCount === this._faces.length;

    const selectAllBtn = root.querySelector('[data-action="toggle-select-all"]');
    if (selectAllBtn) {
      selectAllBtn.textContent = allSelected ? t.clearSelection : t.selectAll;
    }

    const bulkBtn = root.querySelector('[data-action="bulk-discard"]');
    if (bulkBtn) {
      bulkBtn.hidden = selectedCount === 0;
      bulkBtn.textContent = `${t.bulkDiscard} (${selectedCount})`;
    }
  }

  _patchFaceSnapshotInPlace(faceId) {
    const root = this.shadowRoot;
    if (!root || this._activeTab !== "review") return;
    const face = this._faces.find((f) => f.id === faceId);
    if (!face) return;

    let card = null;
    for (const el of root.querySelectorAll(".face-card")) {
      if (el.dataset.faceId === faceId) {
        card = el;
        break;
      }
    }
    if (!card) return;

    const t = this._t.review;
    const showSnap = this._snapshotVisible.has(faceId) && Boolean(face.snapshot_url);
    const imgUrl = showSnap ? face.snapshot_url : face.image_url;
    const media = card.querySelector(".face-media");
    const toggleBtn = card.querySelector('[data-action="toggle-snap"]');

    if (toggleBtn) {
      toggleBtn.textContent = showSnap ? t.viewCrop : t.viewSnapshot;
    }
    if (media && imgUrl) {
      let img = media.querySelector("img");
      if (!img) {
        const ph = media.querySelector(".img-placeholder");
        img = document.createElement("img");
        img.loading = "lazy";
        this._bindSingleImageError(img);
        if (ph) {
          ph.replaceWith(img);
        } else {
          media.appendChild(img);
        }
      }
      const caption = `${this._cameraName(face.camera_id)} — ${
        showSnap ? t.viewSnapshot : t.viewCrop
      }`;
      const subcaption = this._formatTime(face.ts);
      img.alt = caption;
      img.src = imgUrl;
      this._attachZoomClick(img, caption, subcaption);
    }
  }

  _buildIdentifyResultHtml(camId) {
    const t = this._t.cameras;
    const idResult = this._identifyResults[camId];
    if (!idResult) return "";
    if (idResult.results.length === 0) {
      return `<div class="identify-box muted">${escapeHtml(
        t.identifyNoResults
      )}</div>`;
    }
    const rows = idResult.results
      .map(
        (r) => `
          <div class="identify-row">
            <strong>${escapeHtml(
              r.known && r.person ? r.person : this._t.review.unknown
            )}</strong>
            <span class="badge ${
              r.known ? "badge-success" : "badge-neutral"
            }">${escapeHtml(formatPercent(r.confidence))}</span>
            ${
              typeof r.quality?.score === "number"
                ? `<span class="muted">Q: ${escapeHtml(
                    formatPercent(r.quality.score)
                  )}</span>`
                : ""
            }
          </div>
        `
      )
      .join("");
    return `
      <div class="identify-box">
        <div class="identify-title">${escapeHtml(t.identifyResultsTitle)}</div>
        ${rows}
      </div>
    `;
  }

  _patchCamerasDom() {
    if (this._activeTab !== "cameras") return;
    const root = this.shadowRoot;
    if (!root) return;

    const grid = root.querySelector(".cameras-grid");
    if (!grid) {
      if (this._cameras.length > 0) this._requestBackgroundRender();
      return;
    }

    const existingCards = Array.from(grid.querySelectorAll(".camera-card"));
    const existingIds = existingCards.map((el) => el.dataset.cameraId);
    const nextIds = this._cameras.map((c) => c.id);

    if (
      existingIds.length !== nextIds.length ||
      existingIds.some((id, idx) => id !== nextIds[idx])
    ) {
      this._requestBackgroundRender();
      return;
    }

    const t = this._t.cameras;
    const heading = root.querySelector('[data-role="cameras-heading"]');
    if (heading) {
      const nextHeading = `${t.heading} (${this._cameras.length})`;
      if (heading.textContent !== nextHeading) {
        heading.textContent = nextHeading;
      }
    }

    for (let i = 0; i < this._cameras.length; i += 1) {
      const cam = this._cameras[i];
      const card = existingCards[i];
      const statusKey = cam.status || "unknown";
      const statusLabel = t.status[statusKey] || statusKey;
      const identifying = this._identifyingCameras.has(cam.id);

      const nameEl = card.querySelector('[data-role="camera-name"]');
      if (nameEl && nameEl.textContent !== cam.name) {
        nameEl.textContent = cam.name;
      }

      const statusEl = card.querySelector('[data-role="camera-status"]');
      if (statusEl) {
        const nextClass = `badge status-${statusKey}`;
        if (statusEl.className !== nextClass) statusEl.className = nextClass;
        if (statusEl.textContent !== statusLabel) statusEl.textContent = statusLabel;
      }

      const occEl = card.querySelector('[data-role="camera-occupancy"]');
      if (occEl) {
        const nextClass = `badge ${cam.occupancy ? "badge-warning" : "badge-neutral"}`;
        const nextText = cam.occupancy ? t.occupied : t.clear;
        if (occEl.className !== nextClass) occEl.className = nextClass;
        if (occEl.textContent !== nextText) occEl.textContent = nextText;
      }

      const countEl = card.querySelector('[data-role="camera-count"]');
      if (countEl) {
        const nextText = this._formatTemplate(t.peopleCount, {
          count: cam.person_count ?? 0,
        });
        if (countEl.textContent !== nextText) countEl.textContent = nextText;
      }

      const toggleEl = card.querySelector(".camera-toggle");
      const nextChecked = cam.enabled !== false;
      if (toggleEl && toggleEl.checked !== nextChecked) {
        toggleEl.checked = nextChecked;
      }

      const errEl = card.querySelector('[data-role="camera-error"]');
      if (errEl) {
        if (cam.error) {
          errEl.hidden = false;
          if (errEl.textContent !== cam.error) errEl.textContent = cam.error;
        } else {
          errEl.hidden = true;
          errEl.textContent = "";
        }
      }

      const lastFaceEl = card.querySelector('[data-role="camera-last-face"]');
      if (lastFaceEl) {
        const lastFace = cam.last_face;
        const lastFaceText = lastFace
          ? `${lastFace.person || this._t.review.unknown} (${formatPercent(
              lastFace.confidence
            )})`
          : t.noneYet;
        if (lastFaceEl.textContent !== lastFaceText) {
          lastFaceEl.textContent = lastFaceText;
        }
      }

      // Live snapshot slot: keep current live image untouched while online
      const snapshotSlot = card.querySelector('[data-slot="snapshot"]');
      const liveDot = card.querySelector(".live-dot");
      if (liveDot) {
        liveDot.classList.toggle("online", Boolean(cam.snapshot_url));
      }
      const refreshBtn = card.querySelector('[data-action="refresh-snapshot"]');
      if (refreshBtn && !this._refreshingSnapshots.has(cam.id)) {
        refreshBtn.disabled = !cam.snapshot_url;
      }
      if (snapshotSlot) {
        if (!cam.snapshot_url) {
          this._revokeLiveSnapshotBlobUrl(cam.id);
          this._syncImageSlot(
            snapshotSlot,
            null,
            t.liveSnapshot,
            t.offlineNoPreview,
            `${cam.name} — ${t.liveSnapshot}`
          );
        } else if (!snapshotSlot.dataset.currentUrl) {
          this._syncImageSlot(
            snapshotSlot,
            cam.snapshot_url,
            t.liveSnapshot,
            t.offlineNoPreview,
            `${cam.name} — ${t.liveSnapshot}`
          );
        }
      }

      // Last person slot (cached by capture timestamp, zero-404 when null)
      const personSlot = card.querySelector('[data-slot="person"]');
      const personUrl = this._getStableCameraUrl(
        cam.id,
        "person",
        cam.last_person_ts ?? null,
        cam.last_person_url || null
      );
      this._syncImageSlot(
        personSlot,
        personUrl,
        t.latestPerson,
        t.noImage,
        `${cam.name} — ${t.latestPerson}`
      );

      // Last face slot (cached by capture timestamp, zero-404 when null)
      const faceSlot = card.querySelector('[data-slot="face"]');
      const faceTs = cam.last_face_ts ?? cam.last_face?.ts ?? null;
      const faceUrl = this._getStableCameraUrl(
        cam.id,
        "face",
        faceTs,
        cam.last_face_url || null
      );
      this._syncImageSlot(
        faceSlot,
        faceUrl,
        t.latestFace,
        t.noImage,
        `${cam.name} — ${t.latestFace}`
      );

      // Identify button & results
      const idBtn = card.querySelector('[data-action="identify-camera"]');
      if (idBtn) {
        idBtn.disabled = identifying;
        const btnLabel = identifying ? t.identifying : t.whoIsThere;
        if (idBtn.textContent !== btnLabel) idBtn.textContent = btnLabel;
      }

      const idResultsHost = card.querySelector('[data-role="identify-results"]');
      if (idResultsHost) {
        const resTs = String(this._identifyResults[cam.id]?.ts || "");
        if (idResultsHost.dataset.resultTs !== resTs) {
          idResultsHost.dataset.resultTs = resTs;
          idResultsHost.innerHTML = this._buildIdentifyResultHtml(cam.id);
        }
      }
    }
  }

  _cameraName(cameraId) {
    const cam = this._cameras.find((c) => c.id === cameraId);
    return cam ? cam.name : cameraId;
  }

  _getHaCameraEntities() {
    const states = this._hass?.states || {};
    return Object.values(states)
      .filter((s) => s && typeof s.entity_id === "string" && s.entity_id.startsWith("camera."))
      .map((s) => ({
        entity_id: s.entity_id,
        name: s.attributes?.friendly_name || s.entity_id,
      }))
      .sort((a, b) => a.name.localeCompare(b.name));
  }

  _navigateToIntegration() {
    const target = "/config/integrations/integration/ha_vision";
    window.history.pushState(null, "", target);
    window.dispatchEvent(new Event("location-changed"));
  }

  // ---- Review Actions ----

  async _assignFace(faceId, { personId = null, newPersonName = null }) {
    await this._withBusy(`face:${faceId}`, async () => {
      try {
        const payload = { type: "ha_vision/faces/assign", face_id: faceId };
        if (personId) payload.person_id = personId;
        if (newPersonName) payload.new_person_name = newPersonName;
        await this._callWS(payload);
        this._selectedFaces.delete(faceId);
        this._confirmKey = null;
        this._showToast(this._t.review.assignedToast, "success");
        await this._fetchInfo();
        await this._loadFaces(false);
        if (this._faceStatusFilter !== "pending") {
          await this._refreshPendingFacesCount();
        }
        this._hasPendingUpdate = false;
        this._render();
      } catch (err) {
        this._showToast(this._errorMessage(err), "error");
        if (err?.code === "already_assigned" || err?.code === "http_409") {
          await this._loadFaces(true);
        }
      }
    });
  }

  async _discardFace(faceId) {
    await this._withBusy(`face:${faceId}`, async () => {
      try {
        await this._callWS({ type: "ha_vision/faces/discard", face_id: faceId });
        this._selectedFaces.delete(faceId);
        this._confirmKey = null;
        this._showToast(this._t.review.discardedToast, "info");
        await this._loadFaces(false);
        if (this._faceStatusFilter !== "pending") {
          await this._refreshPendingFacesCount();
        }
        this._hasPendingUpdate = false;
        this._render();
      } catch (err) {
        this._showToast(this._errorMessage(err), "error");
      }
    });
  }

  async _deleteFace(faceId) {
    await this._withBusy(`face:${faceId}`, async () => {
      try {
        await this._callWS({ type: "ha_vision/faces/delete", face_id: faceId });
        this._selectedFaces.delete(faceId);
        this._confirmKey = null;
        this._showToast(this._t.review.deletedToast, "info");
        await this._loadFaces(false);
        if (this._faceStatusFilter !== "pending") {
          await this._refreshPendingFacesCount();
        }
        this._hasPendingUpdate = false;
        this._render();
      } catch (err) {
        this._showToast(this._errorMessage(err), "error");
      }
    });
  }

  async _bulkDiscardSelected() {
    const faceIds = Array.from(this._selectedFaces);
    if (!faceIds.length) return;
    await this._withBusy("bulk-discard", async () => {
      try {
        const res = await this._callWS({
          type: "ha_vision/faces/bulk_discard",
          face_ids: faceIds,
        });
        const discarded = Array.isArray(res.discarded) ? res.discarded : [];
        const failed = Array.isArray(res.failed) ? res.failed : [];
        for (const id of discarded) {
          this._selectedFaces.delete(id);
        }
        if (failed.length > 0 && discarded.length > 0) {
          this._showToast(
            this._formatTemplate(this._t.review.bulkDiscardPartialToast, {
              discarded: discarded.length,
              failed: failed.length,
            }),
            "error"
          );
        } else if (failed.length > 0) {
          this._showToast(
            this._formatTemplate(this._t.review.bulkDiscardFailedToast, {
              failed: failed.length,
            }),
            "error"
          );
        } else {
          this._selectedFaces.clear();
          this._showToast(
            this._formatTemplate(this._t.review.bulkDiscardedToast, {
              count: discarded.length,
            }),
            "info"
          );
        }
        await this._loadFaces(false);
        if (this._faceStatusFilter !== "pending") {
          await this._refreshPendingFacesCount();
        }
        this._hasPendingUpdate = false;
        this._render();
      } catch (err) {
        this._showToast(this._errorMessage(err), "error");
      }
    });
  }

  // ---- People Actions ----

  async _createPerson(name, personEntityId) {
    const trimmed = (name || "").trim();
    if (!trimmed) {
      this._showToast(this._t.people.needName, "error");
      return false;
    }
    let created = false;
    await this._withBusy("person:create", async () => {
      try {
        await this._callWS({
          type: "ha_vision/persons/create",
          name: trimmed,
          person_entity_id: personEntityId || null,
        });
        this._showToast(this._t.people.createdToast, "success");
        await this._refreshInfoOnly();
        created = true;
      } catch (err) {
        this._showToast(this._errorMessage(err), "error");
      }
    });
    return created;
  }

  async _updatePerson(personId, name, personEntityId) {
    const trimmed = (name || "").trim();
    if (!trimmed) {
      this._showToast(this._t.people.needName, "error");
      return;
    }
    await this._withBusy(`person:${personId}`, async () => {
      try {
        await this._callWS({
          type: "ha_vision/persons/update",
          person_id: personId,
          name: trimmed,
          person_entity_id: personEntityId || null,
        });
        this._editingPersonId = null;
        this._showToast(this._t.people.updatedToast, "success");
        await this._refreshInfoOnly();
      } catch (err) {
        this._showToast(this._errorMessage(err), "error");
      }
    });
  }

  async _deletePerson(person) {
    await this._withBusy(`person:${person.id}`, async () => {
      try {
        await this._callWS({
          type: "ha_vision/persons/delete",
          person_id: person.id,
        });
        this._confirmKey = null;
        this._expandedPeople.delete(person.id);
        delete this._samplesByPerson[person.id];
        this._showToast(this._t.people.deletedToast, "info");
        await this._refreshInfoOnly();
      } catch (err) {
        this._showToast(this._errorMessage(err), "error");
      }
    });
  }

  async _uploadSample(personId, file) {
    if (!file || !this._entryId) return;
    if (file.size > 10 * 1024 * 1024) {
      this._showToast(this._t.errors.file_too_large, "error");
      return;
    }
    this._uploadingPersonId = personId;
    this._render();
    try {
      const formData = new FormData();
      formData.append("file", file, file.name || "photo.jpg");
      const url = `/api/ha_vision/upload/${encodeURIComponent(
        this._entryId
      )}/${encodeURIComponent(personId)}`;
      const resp = await this._hass.fetchWithAuth(url, {
        method: "POST",
        body: formData,
      });
      let body = null;
      try {
        body = await resp.json();
      } catch {
        body = null;
      }
      if (!resp.ok) {
        const msg = this._errorMessage(body, body?.reason);
        this._showToast(msg, "error");
        return;
      }
      this._showToast(this._t.people.sampleUploadedToast, "success");
      this._expandedPeople.add(personId);
      await this._fetchInfo();
      await this._loadSamples(personId, true);
    } catch (err) {
      this._showToast(this._errorMessage(err), "error");
    } finally {
      this._uploadingPersonId = null;
      this._render();
    }
  }

  async _captureSample(personId, cameraId) {
    if (!cameraId) {
      this._showToast(this._t.people.needCamera, "error");
      return;
    }
    this._capturingPersonId = personId;
    this._render();
    try {
      await this._callWS({
        type: "ha_vision/cameras/capture_sample",
        camera_id: cameraId,
        person_id: personId,
        duration_s: 3.0,
      });
      this._trainCameraPersonId = null;
      this._expandedPeople.add(personId);
      this._showToast(this._t.people.sampleCapturedToast, "success");
      await this._fetchInfo();
      await this._loadSamples(personId, true);
    } catch (err) {
      const reason = err?.code && this._t.errors[err.code] ? err.code : null;
      this._showToast(this._errorMessage(err, reason), "error");
    } finally {
      this._capturingPersonId = null;
      this._render();
    }
  }

  async _deleteSample(personId, sampleId) {
    await this._withBusy(`sample:${sampleId}`, async () => {
      try {
        await this._callWS({
          type: "ha_vision/samples/delete",
          sample_id: sampleId,
        });
        this._confirmKey = null;
        this._showToast(this._t.people.sampleDeletedToast, "info");
        await this._fetchInfo();
        await this._loadSamples(personId, true);
      } catch (err) {
        this._showToast(this._errorMessage(err), "error");
      }
    });
  }

  // ---- Camera Actions ----

  async _addCamera(fd) {
    const t = this._t.cameras;
    const name = String(fd.get("name") || "").trim();
    const sourceType = String(fd.get("source_type") || "rtsp");
    const fps = parseFloat(String(fd.get("fps") || "2.0"));
    const faceFps = parseFloat(String(fd.get("face_fps") || "5.0"));

    if (!name) {
      this._showToast(t.needCameraName, "error");
      return;
    }

    const payload = {
      type: "ha_vision/cameras/add",
      name,
      source_type: sourceType,
      fps: Number.isFinite(fps) ? fps : 2.0,
      face_fps: Number.isFinite(faceFps) ? faceFps : 5.0,
    };

    if (sourceType === "ha_camera") {
      const selectedEntity = String(fd.get("camera_entity_select") || "").trim();
      const manualEntity = String(fd.get("camera_entity_manual") || "").trim();
      const entityId = manualEntity || selectedEntity;
      if (!entityId || !entityId.startsWith("camera.")) {
        this._showToast(t.needHaCameraEntity, "error");
        return;
      }
      payload.camera_entity_id = entityId;
    } else {
      const detectUrl = String(fd.get("detect_url") || "").trim();
      const recordUrl = String(fd.get("record_url") || "").trim();
      if (!detectUrl) {
        this._showToast(t.needDetectUrl, "error");
        return;
      }
      payload.detect_url = detectUrl;
      if (recordUrl) payload.record_url = recordUrl;
    }

    await this._withBusy("camera:add", async () => {
      try {
        await this._callWS(payload);
        this._showAddCameraForm = false;
        this._addCameraDraft = {};
        this._showToast(t.cameraAddedToast, "success");
        // Adding a camera triggers a config entry reload; retry info gently until ready
        let fetched = await this._fetchInfo();
        if (!fetched) {
          await new Promise((r) => setTimeout(r, 900));
          fetched = await this._fetchInfo();
        }
        if (this._entryId && !this._unsubscribe) {
          await this._ensureSubscription();
        }
        this._hasPendingUpdate = false;
        this._render();
        this._syncLiveSnapshotTimer();
      } catch (err) {
        this._showToast(this._errorMessage(err), "error");
      }
    });
  }

  async _toggleCamera(cameraId, enabled) {
    try {
      await this._callWS({
        type: "ha_vision/cameras/set_enabled",
        camera_id: cameraId,
        enabled,
      });
      this._showToast(this._t.cameras.toggleSuccess, "info");
      await this._refreshInfoOnly({ patchIfCameras: true });
    } catch (err) {
      this._showToast(this._errorMessage(err), "error");
      if (this._activeTab === "cameras") {
        this._patchCamerasDom();
      } else {
        this._render();
      }
    }
  }

  async _identifyCamera(cameraId) {
    this._identifyingCameras.add(cameraId);
    if (this._activeTab === "cameras") {
      this._patchCamerasDom();
    } else {
      this._render();
    }
    try {
      const res = await this._callWS({
        type: "ha_vision/cameras/identify",
        camera_id: cameraId,
        duration_s: 3.0,
      });
      this._identifyResults[cameraId] = {
        ts: Date.now() / 1000,
        results: Array.isArray(res.results) ? res.results : [],
      };
    } catch (err) {
      this._showToast(this._errorMessage(err), "error");
    } finally {
      this._identifyingCameras.delete(cameraId);
      if (this._activeTab === "cameras") {
        this._patchCamerasDom();
      } else {
        this._render();
      }
    }
  }

  // ---- Rendering ----

  _renderQualityBadges(quality) {
    if (!quality || typeof quality !== "object") return "";
    const parts = [];
    if (typeof quality.sharpness === "number") {
      parts.push(
        `<span class="chip">${escapeHtml(this._t.review.sharpness)}: ${escapeHtml(
          formatNumber(quality.sharpness, 0)
        )}</span>`
      );
    }
    if (typeof quality.motion === "number") {
      const stillnessPct = Math.max(
        0,
        Math.min(100, Math.round((1 - quality.motion) * 100))
      );
      parts.push(
        `<span class="chip" title="${escapeHtml(
          this._t.review.stillnessHint
        )}">${escapeHtml(this._t.review.stillness)}: ${escapeHtml(
          `${stillnessPct}%`
        )}</span>`
      );
    }
    if (typeof quality.size === "number") {
      parts.push(
        `<span class="chip">${escapeHtml(this._t.review.size)}: ${escapeHtml(
          `${Math.round(quality.size)}px`
        )}</span>`
      );
    }
    return parts.length ? `<div class="chips">${parts.join("")}</div>` : "";
  }

  _renderReviewPagination() {
    if (this._facesTotal <= this._facesLimit && this._facesOffset === 0) {
      return "";
    }
    const t = this._t.review;
    const start = this._faces.length > 0 ? this._facesOffset + 1 : 0;
    const end = Math.min(this._facesOffset + this._faces.length, this._facesTotal);
    const hasPrev = this._facesOffset > 0;
    const hasNext = this._facesOffset + this._facesLimit < this._facesTotal;

    return `
      <nav class="pagination" aria-label="Pagination">
        <button
          type="button"
          class="btn"
          data-action="prev-faces-page"
          ${hasPrev ? "" : "disabled"}
        >&larr; ${escapeHtml(t.prevPage)}</button>
        <span class="muted pagination-info">${escapeHtml(
          this._formatTemplate(t.pageRange, {
            start,
            end,
            total: this._facesTotal,
          })
        )}</span>
        <button
          type="button"
          class="btn"
          data-action="next-faces-page"
          ${hasNext ? "" : "disabled"}
        >${escapeHtml(t.nextPage)} &rarr;</button>
      </nav>
    `;
  }

  _renderReviewTab() {
    const t = this._t.review;
    const selectedCount = this._selectedFaces.size;
    const allSelected =
      this._faces.length > 0 && this._selectedFaces.size === this._faces.length;
    const bulkBusy = this._busyActions.has("bulk-discard");

    const personOptions = this._persons
      .map(
        (p) =>
          `<option value="${escapeHtml(p.id)}">${escapeHtml(p.name)}</option>`
      )
      .join("");

    const cards = this._faces
      .map((face) => {
        const checked = this._selectedFaces.has(face.id);
        const showSnap = this._snapshotVisible.has(face.id) && face.snapshot_url;
        const imgUrl = showSnap ? face.snapshot_url : face.image_url;
        const hasGuess = Boolean(face.predicted_person_id && face.predicted_person);
        const guessLabel = hasGuess
          ? `${face.predicted_person} (${formatPercent(face.confidence)})`
          : `${t.unknown}${
              typeof face.confidence === "number" && face.confidence > 0
                ? ` (${formatPercent(face.confidence)})`
                : ""
            }`;
        const busyKey = `face:${face.id}`;
        const isBusy = this._busyActions.has(busyKey);
        const confirmDelKey = `delete-face:${face.id}`;
        const confirmingDel = this._confirmKey === confirmDelKey;
        const zoomCaption = `${this._cameraName(face.camera_id)} — ${
          showSnap ? t.viewSnapshot : guessLabel
        }`;
        const zoomSub = this._formatTime(face.ts);

        return `
          <article class="card face-card ${checked ? "selected" : ""}" data-face-id="${escapeHtml(
          face.id
        )}">
            <div class="face-media">
              <label class="select-overlay" aria-label="${escapeHtml(t.selectAll)}">
                <input type="checkbox" class="face-select" data-face-id="${escapeHtml(
                  face.id
                )}" ${checked ? "checked" : ""} />
              </label>
              ${
                imgUrl
                  ? `<img
                      class="zoomable"
                      src="${escapeHtml(imgUrl)}"
                      alt="${escapeHtml(guessLabel)}"
                      title="${escapeHtml(t.zoomHint)}"
                      data-lightbox-caption="${escapeHtml(zoomCaption)}"
                      data-lightbox-subcaption="${escapeHtml(zoomSub)}"
                      loading="lazy"
                    />`
                  : `<div class="img-placeholder">${escapeHtml(
                      this._t.cameras.noImage
                    )}</div>`
              }
              ${
                face.snapshot_url
                  ? `<button type="button" class="btn-ghost snap-toggle" data-action="toggle-snap" data-face-id="${escapeHtml(
                      face.id
                    )}">${escapeHtml(showSnap ? t.viewCrop : t.viewSnapshot)}</button>`
                  : ""
              }
            </div>
            <div class="card-body">
              <div class="meta-row">
                <strong class="camera-label">${escapeHtml(
                  this._cameraName(face.camera_id)
                )}</strong>
                <span class="muted">${escapeHtml(this._formatTime(face.ts))}</span>
              </div>
              <div class="guess-row">
                <span class="muted">${escapeHtml(t.guess)}:</span>
                <span class="badge ${
                  hasGuess ? "badge-info" : "badge-neutral"
                }">${escapeHtml(guessLabel)}</span>
              </div>
              ${this._renderQualityBadges(face.quality)}
              <div class="face-actions">
                ${
                  hasGuess
                    ? `<button type="button" class="btn btn-primary" data-action="confirm-face" data-face-id="${escapeHtml(
                        face.id
                      )}" data-person-id="${escapeHtml(
                        face.predicted_person_id
                      )}" data-busy-key="${escapeHtml(busyKey)}" ${
                        isBusy ? "disabled" : ""
                      }>
                        ${escapeHtml(t.confirmAs)}: ${escapeHtml(
                        face.predicted_person
                      )}
                      </button>`
                    : ""
                }
                ${
                  this._persons.length
                    ? `<div class="inline-row">
                        <select class="assign-select" aria-label="${escapeHtml(
                          t.selectPerson
                        )}">
                          <option value="">${escapeHtml(t.selectPerson)}</option>
                          ${personOptions}
                        </select>
                        <button type="button" class="btn" data-action="assign-face" data-face-id="${escapeHtml(
                          face.id
                        )}" data-busy-key="${escapeHtml(busyKey)}" ${
                        isBusy ? "disabled" : ""
                      }>${escapeHtml(t.assignTo)}</button>
                      </div>`
                    : ""
                }
                <div class="inline-row">
                  <input type="text" class="new-person-input" placeholder="${escapeHtml(
                    t.newPersonPlaceholder
                  )}" aria-label="${escapeHtml(t.newPersonPlaceholder)}" />
                  <button type="button" class="btn" data-action="new-person-face" data-face-id="${escapeHtml(
                    face.id
                  )}" data-busy-key="${escapeHtml(busyKey)}" ${
          isBusy ? "disabled" : ""
        }>${escapeHtml(t.createAndAssign)}</button>
                </div>
                <div class="inline-row space-between">
                  ${
                    this._faceStatusFilter !== "discarded"
                      ? `<button type="button" class="btn btn-danger-outline" data-action="discard-face" data-face-id="${escapeHtml(
                          face.id
                        )}" data-busy-key="${escapeHtml(busyKey)}" ${
                          isBusy ? "disabled" : ""
                        }>${escapeHtml(t.discard)}</button>`
                      : "<span></span>"
                  }
                  ${
                    confirmingDel
                      ? `<div class="inline-confirm">
                          <span class="muted">${escapeHtml(t.confirmDeleteFace)}</span>
                          <button type="button" class="btn btn-danger btn-sm" data-action="confirm-delete-face" data-face-id="${escapeHtml(
                            face.id
                          )}" data-busy-key="${escapeHtml(busyKey)}" ${
                          isBusy ? "disabled" : ""
                        }>${escapeHtml(this._t.confirm)}</button>
                          <button type="button" class="btn btn-sm" data-action="cancel-inline-confirm">${escapeHtml(
                            this._t.cancel
                          )}</button>
                        </div>`
                      : `<button type="button" class="btn btn-ghost-danger" data-action="delete-face" data-face-id="${escapeHtml(
                          face.id
                        )}" data-busy-key="${escapeHtml(busyKey)}" ${
                          isBusy ? "disabled" : ""
                        }>${escapeHtml(t.deletePermanently)}</button>`
                  }
                </div>
              </div>
            </div>
          </article>
        `;
      })
      .join("");

    const emptyText =
      this._faceStatusFilter === "pending" ? t.empty : t.emptyFiltered;

    return `
      <section class="section">
        <div class="section-header">
          <div>
            <h2>${escapeHtml(t.heading)} (${escapeHtml(this._facesTotal)})</h2>
          </div>
          <div class="toolbar">
            <div class="segmented" role="group">
              ${["pending", "assigned", "discarded"]
                .map((st) => {
                  const labelKey =
                    st === "pending"
                      ? "filterPending"
                      : st === "assigned"
                        ? "filterAssigned"
                        : "filterDiscarded";
                  return `<button type="button" class="seg-btn ${
                    this._faceStatusFilter === st ? "active" : ""
                  }" data-action="filter-faces" data-status="${st}">${escapeHtml(
                    t[labelKey]
                  )}</button>`;
                })
                .join("")}
            </div>
            ${
              this._faces.length
                ? `<button type="button" class="btn" data-action="toggle-select-all">${escapeHtml(
                    allSelected ? t.clearSelection : t.selectAll
                  )}</button>`
                : ""
            }
            ${
              this._faces.length
                ? `<button
                    type="button"
                    class="btn btn-danger"
                    data-action="bulk-discard"
                    data-busy-key="bulk-discard"
                    ${selectedCount === 0 ? "hidden" : ""}
                    ${bulkBusy ? "disabled" : ""}
                  >${escapeHtml(t.bulkDiscard)} (${selectedCount})</button>`
                : ""
            }
          </div>
        </div>
        ${
          this._faces.length
            ? `<div class="grid review-grid">${cards}</div>${this._renderReviewPagination()}`
            : `<div class="empty-state">${escapeHtml(emptyText)}</div>`
        }
      </section>
    `;
  }

  _renderHaPersonOptions(selectedEntityId) {
    const opts = [
      `<option value="">${escapeHtml(this._t.people.noLink)}</option>`,
    ];
    for (const hp of this._haPersons) {
      const sel = hp.entity_id === selectedEntityId ? "selected" : "";
      opts.push(
        `<option value="${escapeHtml(hp.entity_id)}" ${sel}>${escapeHtml(
          hp.name
        )} (${escapeHtml(hp.entity_id)})</option>`
      );
    }
    return opts.join("");
  }

  _renderPeopleTab() {
    const t = this._t.people;
    const createBusy = this._busyActions.has("person:create");
    const cameraOptions = this._cameras
      .map(
        (c) => `<option value="${escapeHtml(c.id)}">${escapeHtml(c.name)}</option>`
      )
      .join("");

    const personCards = this._persons
      .map((person) => {
        const expanded = this._expandedPeople.has(person.id);
        const editing = this._editingPersonId === person.id;
        const trainingCam = this._trainCameraPersonId === person.id;
        const uploading = this._uploadingPersonId === person.id;
        const capturing = this._capturingPersonId === person.id;
        const samples = this._samplesByPerson[person.id] || [];
        const personBusyKey = `person:${person.id}`;
        const personBusy = this._busyActions.has(personBusyKey);
        const confirmDelPerson = this._confirmKey === `delete-person:${person.id}`;

        const galleryHtml = expanded
          ? `<div class="sample-gallery">
              ${
                samples.length
                  ? samples
                      .map((sample) => {
                        const srcLabel =
                          t.source[sample.source] || sample.source || "";
                        const sampleBusyKey = `sample:${sample.id}`;
                        const sampleBusy = this._busyActions.has(sampleBusyKey);
                        const confirmDelSample =
                          this._confirmKey === `delete-sample:${sample.id}`;
                        return `
                          <div class="sample-item">
                            <img
                              class="zoomable"
                              src="${escapeHtml(sample.image_url)}"
                              alt="${escapeHtml(person.name)}"
                              title="${escapeHtml(this._t.review.zoomHint)}"
                              data-lightbox-caption="${escapeHtml(person.name)}"
                              data-lightbox-subcaption="${escapeHtml(srcLabel)}"
                              loading="lazy"
                            />
                            <div class="sample-meta">
                              <span class="chip">${escapeHtml(srcLabel)}</span>
                              ${
                                typeof sample.quality?.sharpness === "number"
                                  ? `<span class="chip">${escapeHtml(
                                      formatNumber(sample.quality.sharpness, 0)
                                    )}</span>`
                                  : ""
                              }
                            </div>
                            ${
                              confirmDelSample
                                ? `<div class="inline-confirm compact">
                                    <button type="button" class="btn btn-danger btn-sm" data-action="confirm-delete-sample" data-person-id="${escapeHtml(
                                      person.id
                                    )}" data-sample-id="${escapeHtml(
                                      sample.id
                                    )}" data-busy-key="${escapeHtml(
                                      sampleBusyKey
                                    )}" ${sampleBusy ? "disabled" : ""}>${escapeHtml(
                                    t.confirmDeleteSample
                                  )}</button>
                                    <button type="button" class="btn btn-sm" data-action="cancel-inline-confirm">${escapeHtml(
                                      t.cancel
                                    )}</button>
                                  </div>`
                                : `<button type="button" class="btn btn-ghost-danger btn-sm" data-action="delete-sample" data-person-id="${escapeHtml(
                                    person.id
                                  )}" data-sample-id="${escapeHtml(
                                    sample.id
                                  )}" data-busy-key="${escapeHtml(sampleBusyKey)}" ${
                                    sampleBusy ? "disabled" : ""
                                  }>${escapeHtml(t.deleteSample)}</button>`
                            }
                          </div>
                        `;
                      })
                      .join("")
                  : `<p class="muted">${escapeHtml(t.noSamples)}</p>`
              }
            </div>`
          : "";

        return `
          <article class="card person-card" data-person-id="${escapeHtml(
            person.id
          )}">
            <div class="card-body">
              ${
                editing
                  ? `<form class="inline-form edit-person-form" data-person-id="${escapeHtml(
                      person.id
                    )}">
                      <input type="text" name="name" value="${escapeHtml(
                        person.name
                      )}" required />
                      <select name="person_entity_id">
                        ${this._renderHaPersonOptions(person.person_entity_id)}
                      </select>
                      <button type="submit" class="btn btn-primary" data-busy-key="${escapeHtml(
                        personBusyKey
                      )}" ${personBusy ? "disabled" : ""}>${escapeHtml(
                      t.save
                    )}</button>
                      <button type="button" class="btn" data-action="cancel-edit-person">${escapeHtml(
                        t.cancel
                      )}</button>
                    </form>`
                  : `<div class="person-header">
                      <div>
                        <h3>${escapeHtml(person.name)}</h3>
                        <div class="chips">
                          <span class="chip">${escapeHtml(
                            this._formatTemplate(t.samplesCount, {
                              count: person.sample_count ?? 0,
                            })
                          )}</span>
                          ${
                            person.person_entity_id
                              ? `<span class="chip chip-accent">${escapeHtml(
                                  person.person_entity_id
                                )}</span>`
                              : ""
                          }
                        </div>
                      </div>
                      <div class="btn-group">
                        <button type="button" class="btn" data-action="toggle-samples" data-person-id="${escapeHtml(
                          person.id
                        )}">${escapeHtml(
                      expanded ? t.hideSamples : t.showSamples
                    )}</button>
                        <button type="button" class="btn" data-action="edit-person" data-person-id="${escapeHtml(
                          person.id
                        )}">${escapeHtml(t.edit)}</button>
                        ${
                          confirmDelPerson
                            ? `<div class="inline-confirm">
                                <span class="muted">${escapeHtml(
                                  t.confirmDeleteInline
                                )}</span>
                                <button type="button" class="btn btn-danger btn-sm" data-action="confirm-delete-person" data-person-id="${escapeHtml(
                                  person.id
                                )}" data-busy-key="${escapeHtml(
                                  personBusyKey
                                )}" ${personBusy ? "disabled" : ""}>${escapeHtml(
                                this._t.confirm
                              )}</button>
                                <button type="button" class="btn btn-sm" data-action="cancel-inline-confirm">${escapeHtml(
                                  t.cancel
                                )}</button>
                              </div>`
                            : `<button type="button" class="btn btn-danger-outline" data-action="delete-person" data-person-id="${escapeHtml(
                                person.id
                              )}" data-busy-key="${escapeHtml(personBusyKey)}" ${
                                personBusy ? "disabled" : ""
                              }>${escapeHtml(t.delete)}</button>`
                        }
                      </div>
                    </div>`
              }

              <div class="train-bar">
                <label class="btn btn-primary upload-label ${
                  uploading ? "disabled" : ""
                }">
                  ${escapeHtml(uploading ? t.uploading : t.uploadPhoto)}
                  <input type="file" accept="image/*" class="upload-input" data-person-id="${escapeHtml(
                    person.id
                  )}" ${uploading ? "disabled" : ""} />
                </label>
                <label class="btn upload-label ${uploading ? "disabled" : ""}">
                  ${escapeHtml(t.takeSelfie)}
                  <input type="file" accept="image/*" capture="user" class="upload-input" data-person-id="${escapeHtml(
                    person.id
                  )}" ${uploading ? "disabled" : ""} />
                </label>
                <button type="button" class="btn" data-action="toggle-train-camera" data-person-id="${escapeHtml(
                  person.id
                )}" ${this._cameras.length === 0 ? "disabled" : ""}>${escapeHtml(
          t.trainCamera
        )}</button>
              </div>

              ${
                trainingCam
                  ? `<div class="train-camera-box">
                      <select class="capture-camera-select" aria-label="${escapeHtml(
                        t.selectCamera
                      )}">
                        <option value="">${escapeHtml(t.selectCamera)}</option>
                        ${cameraOptions}
                      </select>
                      <button type="button" class="btn btn-primary" data-action="capture-sample" data-person-id="${escapeHtml(
                        person.id
                      )}" ${capturing ? "disabled" : ""}>${escapeHtml(
                      capturing ? t.capturing : t.captureNow
                    )}</button>
                    </div>`
                  : ""
              }

              ${galleryHtml}
            </div>
          </article>
        `;
      })
      .join("");

    return `
      <section class="section">
        <div class="section-header">
          <h2>${escapeHtml(t.heading)} (${this._persons.length})</h2>
        </div>

        <div class="tip-banner">${escapeHtml(t.uploadTip)}</div>

        <form class="card create-person-form" id="create-person-form">
          <div class="card-body inline-form">
            <input type="text" name="name" placeholder="${escapeHtml(
              t.namePlaceholder
            )}" aria-label="${escapeHtml(t.namePlaceholder)}" required />
            <select name="person_entity_id" aria-label="${escapeHtml(t.linkEntity)}">
              ${this._renderHaPersonOptions(null)}
            </select>
            <button type="submit" class="btn btn-primary" data-busy-key="person:create" ${
              createBusy ? "disabled" : ""
            }>${escapeHtml(t.create)}</button>
          </div>
        </form>

        ${
          this._persons.length
            ? `<div class="stack">${personCards}</div>`
            : `<div class="empty-state">${escapeHtml(t.empty)}</div>`
        }
      </section>
    `;
  }

  _renderAddCameraForm() {
    if (!this._showAddCameraForm) return "";
    const t = this._t.cameras;
    const isHa = this._addCameraSourceType === "ha_camera";
    const adding = this._busyActions.has("camera:add");
    const haCameras = this._getHaCameraEntities();
    const d = this._addCameraDraft || {};

    return `
      <form class="card add-camera-card" id="add-camera-form">
        <div class="card-body">
          <div class="meta-row">
            <h3>${escapeHtml(t.addCameraTitle)}</h3>
            <button type="button" class="btn btn-ghost btn-sm" data-action="toggle-add-camera">${escapeHtml(
              this._t.cancel
            )}</button>
          </div>

          <input type="hidden" name="source_type" value="${escapeHtml(
            this._addCameraSourceType
          )}" />

          <div class="form-grid">
            <label class="field">
              <span class="field-label">${escapeHtml(t.cameraName)}</span>
              <input type="text" name="name" value="${escapeHtml(
                d.name || ""
              )}" placeholder="${escapeHtml(
                t.cameraNamePlaceholder
              )}" required />
            </label>

            <div class="field">
              <span class="field-label">${escapeHtml(t.sourceType)}</span>
              <div class="segmented" role="group">
                <button type="button" class="seg-btn ${
                  !isHa ? "active" : ""
                }" data-action="set-camera-source" data-source-type="rtsp">${escapeHtml(
      t.sourceRtsp
    )}</button>
                <button type="button" class="seg-btn ${
                  isHa ? "active" : ""
                }" data-action="set-camera-source" data-source-type="ha_camera">${escapeHtml(
      t.sourceHaCamera
    )}</button>
              </div>
            </div>
          </div>

          ${
            isHa
              ? `<div class="form-stack">
                  <label class="field">
                    <span class="field-label">${escapeHtml(t.haCameraEntity)}</span>
                    ${
                      haCameras.length
                        ? `<select name="camera_entity_select">
                            <option value="">${escapeHtml(t.selectHaCamera)}</option>
                            ${haCameras
                              .map(
                                (c) =>
                                  `<option value="${escapeHtml(
                                    c.entity_id
                                  )}" ${
                                    d.camera_entity_select === c.entity_id
                                      ? "selected"
                                      : ""
                                  }>${escapeHtml(c.name)} (${escapeHtml(
                                    c.entity_id
                                  )})</option>`
                              )
                              .join("")}
                          </select>`
                        : `<span class="muted">${escapeHtml(t.noHaCameras)}</span>`
                    }
                  </label>
                  <label class="field">
                    <input type="text" name="camera_entity_manual" value="${escapeHtml(
                      d.camera_entity_manual || ""
                    )}" placeholder="${escapeHtml(
                      t.haCameraManualPlaceholder
                    )}" aria-label="${escapeHtml(t.haCameraEntity)}" />
                  </label>
                </div>`
              : `<div class="form-stack">
                  <label class="field">
                    <span class="field-label">${escapeHtml(t.detectUrl)}</span>
                    <input type="text" name="detect_url" value="${escapeHtml(
                      d.detect_url || ""
                    )}" placeholder="${escapeHtml(
                      t.detectUrlPlaceholder
                    )}" required />
                  </label>
                  <label class="field">
                    <span class="field-label">${escapeHtml(t.recordUrl)}</span>
                    <input type="text" name="record_url" value="${escapeHtml(
                      d.record_url || ""
                    )}" placeholder="${escapeHtml(
                      t.recordUrlPlaceholder
                    )}" />
                  </label>
                  <div class="tip-banner compact">${escapeHtml(
                    t.rtspSecretTip
                  )}</div>
                </div>`
          }

          <div class="form-grid">
            <label class="field">
              <span class="field-label">${escapeHtml(t.fpsLabel)}</span>
              <input type="number" name="fps" min="0.5" max="15" step="0.5" value="${escapeHtml(
                d.fps || "2.0"
              )}" />
            </label>
            <label class="field">
              <span class="field-label">${escapeHtml(t.faceFpsLabel)}</span>
              <input type="number" name="face_fps" min="1" max="15" step="0.5" value="${escapeHtml(
                d.face_fps || "5.0"
              )}" />
            </label>
          </div>

          <div class="btn-group">
            <button type="submit" class="btn btn-primary" data-busy-key="camera:add" ${
              adding ? "disabled" : ""
            }>${escapeHtml(adding ? t.addingCamera : t.submitAddCamera)}</button>
            <button type="button" class="btn" data-action="toggle-add-camera">${escapeHtml(
              this._t.cancel
            )}</button>
          </div>
        </div>
      </form>
    `;
  }

  _renderCamerasTab() {
    const t = this._t.cameras;
    const cards = this._cameras
      .map((cam) => {
        const statusKey = cam.status || "unknown";
        const statusLabel = t.status[statusKey] || statusKey;
        const identifying = this._identifyingCameras.has(cam.id);
        const idResult = this._identifyResults[cam.id];
        const lastFace = cam.last_face;
        const lastFaceText = lastFace
          ? `${lastFace.person || this._t.review.unknown} (${formatPercent(
              lastFace.confidence
            )})`
          : t.noneYet;

        const liveUrl =
          this._liveSnapshotBlobUrls.get(cam.id) || cam.snapshot_url || null;
        const personUrl = this._getStableCameraUrl(
          cam.id,
          "person",
          cam.last_person_ts ?? null,
          cam.last_person_url || null
        );
        const faceTs = cam.last_face_ts ?? cam.last_face?.ts ?? null;
        const faceUrl = this._getStableCameraUrl(
          cam.id,
          "face",
          faceTs,
          cam.last_face_url || null
        );

        const idResultHtml = this._buildIdentifyResultHtml(cam.id);

        return `
          <article class="card camera-card" data-camera-id="${escapeHtml(cam.id)}">
            <div class="card-body">
              <div class="camera-header">
                <div>
                  <h3 data-role="camera-name">${escapeHtml(cam.name)}</h3>
                  <div class="chips">
                    <span class="badge status-${escapeHtml(
                      statusKey
                    )}" data-role="camera-status">${escapeHtml(statusLabel)}</span>
                    <span class="badge ${
                      cam.occupancy ? "badge-warning" : "badge-neutral"
                    }" data-role="camera-occupancy">${escapeHtml(
          cam.occupancy ? t.occupied : t.clear
        )}</span>
                    <span class="chip" data-role="camera-count">${escapeHtml(
                      this._formatTemplate(t.peopleCount, {
                        count: cam.person_count ?? 0,
                      })
                    )}</span>
                  </div>
                </div>
                <label class="switch-label">
                  <input type="checkbox" class="camera-toggle" data-camera-id="${escapeHtml(
                    cam.id
                  )}" ${cam.enabled !== false ? "checked" : ""} />
                  <span>${escapeHtml(t.detectionEnabled)}</span>
                </label>
              </div>

              <div class="error-inline" data-role="camera-error" ${
                cam.error ? "" : "hidden"
              }>${escapeHtml(cam.error || "")}</div>

              <figure class="preview-box preview-live">
                <div class="live-caption-row">
                  <figcaption class="live-caption">
                    <span class="live-dot ${cam.snapshot_url ? "online" : ""}"></span>
                    ${escapeHtml(t.liveSnapshot)}
                  </figcaption>
                  <button
                    type="button"
                    class="btn-icon"
                    data-action="refresh-snapshot"
                    data-camera-id="${escapeHtml(cam.id)}"
                    title="${escapeHtml(t.refreshSnapshot)}"
                    aria-label="${escapeHtml(t.refreshSnapshot)}"
                    ${cam.snapshot_url ? "" : "disabled"}
                  >&#8635;</button>
                </div>
                <div class="preview-media" data-slot="snapshot" ${
                  liveUrl ? `data-current-url="${escapeHtml(liveUrl)}"` : ""
                }>
                  ${
                    liveUrl
                      ? `<img
                          class="zoomable"
                          src="${escapeHtml(liveUrl)}"
                          alt="${escapeHtml(t.liveSnapshot)}"
                          title="${escapeHtml(this._t.review.zoomHint)}"
                          data-lightbox-caption="${escapeHtml(
                            `${cam.name} — ${t.liveSnapshot}`
                          )}"
                        />`
                      : `<div class="img-placeholder">${escapeHtml(
                          t.offlineNoPreview
                        )}</div>`
                  }
                </div>
              </figure>

              <div class="camera-previews">
                <figure class="preview-box">
                  <figcaption>${escapeHtml(t.latestPerson)}</figcaption>
                  <div class="preview-media" data-slot="person" ${
                    personUrl ? `data-current-url="${escapeHtml(personUrl)}"` : ""
                  }>
                    ${
                      personUrl
                        ? `<img
                            class="zoomable"
                            src="${escapeHtml(personUrl)}"
                            alt="${escapeHtml(t.latestPerson)}"
                            title="${escapeHtml(this._t.review.zoomHint)}"
                            data-lightbox-caption="${escapeHtml(
                              `${cam.name} — ${t.latestPerson}`
                            )}"
                            loading="lazy"
                          />`
                        : `<div class="img-placeholder">${escapeHtml(t.noImage)}</div>`
                    }
                  </div>
                </figure>
                <figure class="preview-box preview-face">
                  <figcaption>${escapeHtml(t.latestFace)}</figcaption>
                  <div class="preview-media" data-slot="face" ${
                    faceUrl ? `data-current-url="${escapeHtml(faceUrl)}"` : ""
                  }>
                    ${
                      faceUrl
                        ? `<img
                            class="zoomable"
                            src="${escapeHtml(faceUrl)}"
                            alt="${escapeHtml(t.latestFace)}"
                            title="${escapeHtml(this._t.review.zoomHint)}"
                            data-lightbox-caption="${escapeHtml(
                              `${cam.name} — ${t.latestFace}`
                            )}"
                            loading="lazy"
                          />`
                        : `<div class="img-placeholder">${escapeHtml(t.noImage)}</div>`
                    }
                  </div>
                </figure>
              </div>

              <div class="meta-row">
                <span class="muted">${escapeHtml(t.lastFace)}:</span>
                <strong data-role="camera-last-face">${escapeHtml(
                  lastFaceText
                )}</strong>
              </div>

              <div class="camera-actions">
                <button type="button" class="btn btn-primary" data-action="identify-camera" data-camera-id="${escapeHtml(
                  cam.id
                )}" ${identifying ? "disabled" : ""}>${escapeHtml(
          identifying ? t.identifying : t.whoIsThere
        )}</button>
              </div>

              <div data-role="identify-results" data-result-ts="${escapeHtml(
                String(idResult?.ts || "")
              )}">${idResultHtml}</div>
            </div>
          </article>
        `;
      })
      .join("");

    return `
      <section class="section">
        <div class="section-header">
          <h2 data-role="cameras-heading">${escapeHtml(t.heading)} (${
      this._cameras.length
    })</h2>
          <div class="toolbar">
            <button type="button" class="btn btn-primary" data-action="toggle-add-camera">
              ${escapeHtml(this._showAddCameraForm ? this._t.cancel : `+ ${t.addCamera}`)}
            </button>
          </div>
        </div>
        ${this._renderAddCameraForm()}
        ${
          this._cameras.length
            ? `<div class="grid cameras-grid">${cards}</div>`
            : `<div class="empty-state">${escapeHtml(t.empty)}</div>`
        }
      </section>
    `;
  }

  _renderSettingsTab() {
    this._lastSettingsSignature = this._computeSettingsSignature();
    const t = this._t.settings;
    const h = this._health || {};
    const s = this._settings || {};

    const kv = (label, value) => `
      <div class="kv-row">
        <span class="muted">${escapeHtml(label)}</span>
        <strong>${escapeHtml(value)}</strong>
      </div>
    `;

    return `
      <section class="section">
        <div class="section-header">
          <h2>${escapeHtml(t.heading)}</h2>
        </div>

        <div class="grid settings-grid">
          <article class="card">
            <div class="card-body">
              <h3>${escapeHtml(t.engineHealth)}</h3>
              ${kv(t.status, this._connected ? this._t.connected : this._t.disconnected)}
              ${kv(t.version, h.version ?? "—")}
              ${kv(t.device, h.device ?? s.device ?? "—")}
              ${kv(
                t.modelsLoaded,
                typeof h.models_loaded === "boolean"
                  ? h.models_loaded
                    ? t.yes
                    : t.no
                  : "—"
              )}
              ${kv(t.camerasCount, String(h.cameras_count ?? this._cameras.length))}
              ${kv(t.personsCount, String(h.persons_count ?? this._persons.length))}
            </div>
          </article>

          <article class="card">
            <div class="card-body">
              <h3>${escapeHtml(t.thresholds)}</h3>
              ${kv(t.recognitionThreshold, formatPercent(s.recognition_threshold))}
              ${kv(t.reviewMargin, formatPercent(s.review_margin))}
              ${kv(
                t.minFaceSize,
                typeof s.min_face_size === "number" ? `${s.min_face_size} px` : "—"
              )}
              ${kv(t.minSharpness, formatNumber(s.min_sharpness, 1))}
              ${kv(t.maxMotion, formatNumber(s.max_motion, 2))}
              ${kv(t.maxYaw, formatNumber(s.max_yaw, 2))}
              ${kv(t.maxPitch, formatNumber(s.max_pitch, 2))}
              ${kv(
                t.maxRoll,
                typeof s.max_roll_deg === "number" ? `${s.max_roll_deg}°` : "—"
              )}
              ${kv(t.minDetScore, formatPercent(s.min_det_score))}
              ${kv(
                t.bestShotWindow,
                typeof s.best_shot_window_s === "number"
                  ? `${s.best_shot_window_s} s`
                  : "—"
              )}
              ${kv(
                t.cooldown,
                typeof s.recognition_cooldown_s === "number"
                  ? `${s.recognition_cooldown_s} s`
                  : "—"
              )}
              ${kv(
                t.retention,
                typeof s.retention_days === "number"
                  ? `${s.retention_days} ${t.days} / ${
                      s.max_review_faces ?? "—"
                    } ${t.faces}`
                  : "—"
              )}
            </div>
          </article>
        </div>

        <article class="card">
          <div class="card-body">
            <h3>${escapeHtml(t.qualityExplainerTitle)}</h3>
            <p class="body-copy">${escapeHtml(t.qualityExplainerBody)}</p>
          </div>
        </article>

        <article class="card">
          <div class="card-body settings-cta">
            <div>
              <h3>${escapeHtml(t.manageIntegration)}</h3>
              <p class="muted">${escapeHtml(t.manageIntegrationHint)}</p>
            </div>
            <a class="btn btn-primary" href="/config/integrations/integration/ha_vision" data-action="open-integration">${escapeHtml(
              t.openOptionsBtn
            )}</a>
          </div>
        </article>
      </section>
    `;
  }

  _render() {
    this._hasPendingUpdate = false;
    const t = this._t;
    const tabs = [
      {
        id: "review",
        label: t.tabs.review,
        badge: this._pendingFacesTotal > 0 ? this._pendingFacesTotal : null,
      },
      { id: "people", label: t.tabs.people, badge: this._persons.length || null },
      { id: "cameras", label: t.tabs.cameras, badge: this._cameras.length || null },
      { id: "settings", label: t.tabs.settings, badge: null },
    ];

    let contentHtml = "";
    if (this._loading && !this._entryId) {
      contentHtml = `<div class="empty-state">${escapeHtml(t.loading)}</div>`;
    } else if (!this._entryId) {
      contentHtml = `
        <div class="empty-state">
          <p>${escapeHtml(t.noEntry)}</p>
          <a class="btn btn-primary" href="/config/integrations/integration/ha_vision" data-action="open-integration">${escapeHtml(
            t.openIntegrations
          )}</a>
        </div>
      `;
    } else if (this._activeTab === "review") {
      contentHtml = this._renderReviewTab();
    } else if (this._activeTab === "people") {
      contentHtml = this._renderPeopleTab();
    } else if (this._activeTab === "cameras") {
      contentHtml = this._renderCamerasTab();
    } else {
      contentHtml = this._renderSettingsTab();
    }

    this.shadowRoot.innerHTML = `
      <style>
        :host {
          display: block;
          min-height: 100vh;
          background: var(--primary-background-color, #fafafa);
          color: var(--primary-text-color, #212121);
          font-family: var(--paper-font-body1_-_font-family, Roboto, system-ui, -apple-system, sans-serif);
          box-sizing: border-box;
        }
        *, *::before, *::after { box-sizing: border-box; }

        .topbar {
          position: sticky;
          top: 0;
          z-index: 20;
          background: var(--app-header-background-color, var(--primary-color, #03a9f4));
          color: var(--app-header-text-color, #ffffff);
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 12px;
          padding: 0 16px;
          height: 56px;
          box-shadow: 0 2px 4px rgba(0, 0, 0, 0.14);
        }
        .topbar-left {
          display: flex;
          align-items: center;
          gap: 10px;
          min-width: 0;
        }
        .brand-icon {
          width: 32px;
          height: 32px;
          border-radius: 7px;
          flex-shrink: 0;
          display: block;
          object-fit: contain;
        }
        .menu-btn {
          background: transparent;
          border: none;
          color: inherit;
          cursor: pointer;
          font-size: 22px;
          line-height: 1;
          padding: 8px;
          border-radius: 50%;
          display: inline-flex;
          align-items: center;
          justify-content: center;
        }
        .menu-btn:hover { background: rgba(255, 255, 255, 0.14); }
        .topbar h1 {
          margin: 0;
          font-size: 1.2rem;
          font-weight: 500;
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
        }
        .topbar-right {
          display: flex;
          align-items: center;
          gap: 10px;
        }
        .conn-pill {
          display: inline-flex;
          align-items: center;
          gap: 6px;
          padding: 4px 10px;
          border-radius: 999px;
          font-size: 0.78rem;
          font-weight: 600;
          background: rgba(255, 255, 255, 0.18);
        }
        .conn-dot {
          width: 8px;
          height: 8px;
          border-radius: 50%;
          background: var(--error-color, #db4437);
        }
        .conn-pill.ok .conn-dot {
          background: var(--success-color, #43a047);
        }

        .tabs {
          display: flex;
          gap: 4px;
          padding: 0 16px;
          background: var(--card-background-color, #ffffff);
          border-bottom: 1px solid var(--divider-color, rgba(0, 0, 0, 0.12));
          overflow-x: auto;
        }
        .tab-btn {
          background: transparent;
          border: none;
          border-bottom: 3px solid transparent;
          color: var(--secondary-text-color, #727272);
          padding: 12px 16px;
          font-size: 0.92rem;
          font-weight: 500;
          cursor: pointer;
          white-space: nowrap;
          display: inline-flex;
          align-items: center;
          gap: 8px;
        }
        .tab-btn.active {
          color: var(--primary-color, #03a9f4);
          border-bottom-color: var(--primary-color, #03a9f4);
        }
        .tab-count {
          background: var(--secondary-background-color, rgba(127, 127, 127, 0.15));
          color: var(--primary-text-color, inherit);
          border-radius: 999px;
          padding: 1px 7px;
          font-size: 0.75rem;
        }

        .conn-banner {
          max-width: 1280px;
          margin: 12px auto 0;
          padding: 10px 16px;
          border-radius: 10px;
          background: rgba(219, 68, 55, 0.14);
          border: 1px solid rgba(219, 68, 55, 0.35);
          color: var(--error-color, #c62828);
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 12px;
          flex-wrap: wrap;
          font-size: 0.88rem;
        }
        .update-pill {
          position: fixed;
          bottom: 20px;
          left: 50%;
          transform: translateX(-50%);
          z-index: 90;
          display: inline-flex;
          align-items: center;
          gap: 10px;
          padding: 8px 14px;
          border-radius: 999px;
          background: var(--card-background-color, #ffffff);
          color: var(--primary-text-color, #212121);
          border: 1px solid var(--primary-color, #03a9f4);
          box-shadow: 0 4px 16px rgba(0, 0, 0, 0.22);
          font-size: 0.86rem;
        }

        main {
          max-width: 1280px;
          margin: 0 auto;
          padding: 16px;
        }
        .section {
          display: flex;
          flex-direction: column;
          gap: 16px;
        }
        .section-header {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          justify-content: space-between;
          gap: 12px;
        }
        .section-header h2 {
          margin: 0;
          font-size: 1.15rem;
          font-weight: 500;
        }
        .toolbar {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          gap: 8px;
        }

        .segmented {
          display: inline-flex;
          border: 1px solid var(--divider-color, rgba(0, 0, 0, 0.18));
          border-radius: 8px;
          overflow: hidden;
        }
        .seg-btn {
          background: var(--card-background-color, #ffffff);
          color: var(--primary-text-color, #212121);
          border: none;
          padding: 6px 12px;
          cursor: pointer;
          font-size: 0.85rem;
        }
        .seg-btn.active {
          background: var(--primary-color, #03a9f4);
          color: #ffffff;
        }

        .grid {
          display: grid;
          gap: 16px;
        }
        .review-grid {
          grid-template-columns: repeat(auto-fill, minmax(290px, 1fr));
        }
        .cameras-grid {
          grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
        }
        .settings-grid {
          grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
        }
        .stack {
          display: flex;
          flex-direction: column;
          gap: 14px;
        }

        .card {
          background: var(--card-background-color, #ffffff);
          border: 1px solid var(--ha-card-border-color, var(--divider-color, rgba(0, 0, 0, 0.12)));
          border-radius: var(--ha-card-border-radius, 12px);
          overflow: hidden;
          box-shadow: var(--ha-card-box-shadow, 0 1px 3px rgba(0, 0, 0, 0.08));
        }
        .face-card.selected {
          outline: 2px solid var(--primary-color, #03a9f4);
        }
        .card-body {
          padding: 14px;
          display: flex;
          flex-direction: column;
          gap: 10px;
        }
        .card h3 {
          margin: 0;
          font-size: 1.02rem;
          font-weight: 600;
        }

        .zoomable {
          cursor: zoom-in;
          transition: filter 0.12s ease;
        }
        .zoomable:hover {
          filter: brightness(1.05);
        }

        .face-media {
          position: relative;
          background: var(--secondary-background-color, #1c1c1c);
          aspect-ratio: 4 / 3;
          display: flex;
          align-items: center;
          justify-content: center;
          overflow: hidden;
        }
        .face-media img {
          width: 100%;
          height: 100%;
          object-fit: cover;
        }
        .select-overlay {
          position: absolute;
          top: 8px;
          left: 8px;
          z-index: 2;
          background: rgba(0, 0, 0, 0.55);
          padding: 6px;
          border-radius: 8px;
          display: inline-flex;
          cursor: pointer;
        }
        .select-overlay input {
          width: 18px;
          height: 18px;
          margin: 0;
          cursor: pointer;
        }
        .snap-toggle {
          position: absolute;
          bottom: 8px;
          right: 8px;
          z-index: 2;
          background: rgba(0, 0, 0, 0.65) !important;
          color: #ffffff !important;
          border-radius: 8px;
          padding: 4px 10px;
          font-size: 0.78rem;
        }

        .pagination {
          display: flex;
          align-items: center;
          justify-content: center;
          gap: 14px;
          padding-top: 4px;
        }
        .pagination-info {
          font-variant-numeric: tabular-nums;
        }

        .meta-row, .guess-row, .inline-row, .person-header, .camera-header, .settings-cta {
          display: flex;
          align-items: center;
          gap: 8px;
          flex-wrap: wrap;
        }
        .meta-row, .person-header, .camera-header, .settings-cta, .space-between {
          justify-content: space-between;
        }
        .inline-confirm {
          display: inline-flex;
          align-items: center;
          gap: 6px;
          flex-wrap: wrap;
        }
        .inline-confirm.compact {
          justify-content: space-between;
          width: 100%;
        }
        .muted { color: var(--secondary-text-color, #727272); font-size: 0.86rem; }
        .body-copy { margin: 0; line-height: 1.5; font-size: 0.92rem; }

        .chips {
          display: flex;
          flex-wrap: wrap;
          gap: 6px;
        }
        .chip, .badge {
          display: inline-flex;
          align-items: center;
          padding: 2px 8px;
          border-radius: 999px;
          font-size: 0.76rem;
          font-weight: 500;
        }
        .chip {
          background: var(--secondary-background-color, rgba(127, 127, 127, 0.14));
          color: var(--primary-text-color, inherit);
        }
        .chip-accent {
          background: rgba(3, 169, 244, 0.15);
          color: var(--primary-color, #03a9f4);
        }
        .badge-info {
          background: rgba(3, 169, 244, 0.16);
          color: var(--primary-color, #03a9f4);
        }
        .badge-success, .status-online {
          background: rgba(67, 160, 71, 0.18);
          color: var(--success-color, #2e7d32);
        }
        .badge-warning, .status-starting {
          background: rgba(255, 152, 0, 0.2);
          color: var(--warning-color, #ef6c00);
        }
        .status-offline, .status-error {
          background: rgba(219, 68, 55, 0.18);
          color: var(--error-color, #c62828);
        }
        .badge-neutral, .status-disabled, .status-unknown {
          background: var(--secondary-background-color, rgba(127, 127, 127, 0.16));
          color: var(--secondary-text-color, #666666);
        }

        .face-actions {
          display: flex;
          flex-direction: column;
          gap: 8px;
          margin-top: 4px;
        }
        .inline-row input, .inline-row select, .inline-form input, .inline-form select, .train-camera-box select, .field input, .field select {
          flex: 1 1 130px;
          min-width: 0;
          padding: 7px 10px;
          border-radius: 8px;
          border: 1px solid var(--divider-color, rgba(0, 0, 0, 0.22));
          background: var(--primary-background-color, #ffffff);
          color: var(--primary-text-color, #212121);
          font-size: 0.88rem;
        }
        .field input, .field select {
          flex: none;
          width: 100%;
        }
        .inline-form {
          display: flex;
          flex-wrap: wrap;
          gap: 10px;
          align-items: center;
        }
        .form-grid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
          gap: 12px;
        }
        .form-stack {
          display: flex;
          flex-direction: column;
          gap: 10px;
        }
        .field {
          display: flex;
          flex-direction: column;
          gap: 5px;
        }
        .field-label {
          font-size: 0.82rem;
          font-weight: 500;
          color: var(--secondary-text-color, #727272);
        }
        .add-camera-card {
          border-color: var(--primary-color, #03a9f4);
        }

        .btn, .btn-ghost {
          display: inline-flex;
          align-items: center;
          justify-content: center;
          gap: 6px;
          padding: 7px 12px;
          border-radius: 8px;
          border: 1px solid var(--divider-color, rgba(0, 0, 0, 0.18));
          background: var(--secondary-background-color, rgba(127, 127, 127, 0.08));
          color: var(--primary-text-color, #212121);
          font-size: 0.86rem;
          font-weight: 500;
          cursor: pointer;
          text-decoration: none;
          white-space: nowrap;
        }
        .btn:hover:not(:disabled) { filter: brightness(0.95); }
        .btn:disabled, .btn.disabled { opacity: 0.55; cursor: not-allowed; }
        .btn-primary {
          background: var(--primary-color, #03a9f4);
          color: #ffffff;
          border-color: transparent;
        }
        .btn-danger {
          background: var(--error-color, #db4437);
          color: #ffffff;
          border-color: transparent;
        }
        .btn-danger-outline {
          border-color: var(--error-color, #db4437);
          color: var(--error-color, #db4437);
          background: transparent;
        }
        .btn-ghost, .btn-ghost-danger {
          background: transparent;
          border-color: transparent;
        }
        .btn-ghost-danger { color: var(--error-color, #db4437); }
        .btn-sm { padding: 4px 8px; font-size: 0.78rem; }
        .btn-group, .train-bar, .train-camera-box {
          display: flex;
          flex-wrap: wrap;
          gap: 8px;
          align-items: center;
        }
        .upload-label { position: relative; overflow: hidden; }
        .upload-input {
          position: absolute;
          inset: 0;
          opacity: 0;
          cursor: pointer;
        }

        .tip-banner {
          background: rgba(3, 169, 244, 0.1);
          border-left: 4px solid var(--primary-color, #03a9f4);
          padding: 10px 14px;
          border-radius: 8px;
          font-size: 0.88rem;
          line-height: 1.45;
        }
        .tip-banner.compact {
          padding: 7px 10px;
          font-size: 0.82rem;
        }

        .sample-gallery {
          display: grid;
          grid-template-columns: repeat(auto-fill, minmax(115px, 1fr));
          gap: 10px;
          padding-top: 8px;
          border-top: 1px solid var(--divider-color, rgba(0, 0, 0, 0.1));
        }
        .sample-item {
          display: flex;
          flex-direction: column;
          gap: 6px;
          background: var(--secondary-background-color, rgba(127, 127, 127, 0.08));
          border-radius: 8px;
          padding: 6px;
        }
        .sample-item img {
          width: 100%;
          aspect-ratio: 1;
          object-fit: cover;
          border-radius: 6px;
        }
        .sample-meta {
          display: flex;
          gap: 4px;
          flex-wrap: wrap;
        }

        .preview-live {
          gap: 6px;
        }
        .live-caption-row {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 8px;
        }
        .live-caption {
          display: inline-flex;
          align-items: center;
          gap: 6px;
          font-weight: 500;
        }
        .live-dot {
          width: 7px;
          height: 7px;
          border-radius: 50%;
          background: var(--secondary-text-color, #9e9e9e);
        }
        .live-dot.online {
          background: var(--success-color, #43a047);
        }
        .btn-icon {
          background: transparent;
          border: 1px solid var(--divider-color, rgba(0, 0, 0, 0.16));
          color: var(--secondary-text-color, #727272);
          border-radius: 6px;
          width: 26px;
          height: 26px;
          display: inline-flex;
          align-items: center;
          justify-content: center;
          cursor: pointer;
          font-size: 0.9rem;
          line-height: 1;
          padding: 0;
        }
        .btn-icon:hover:not(:disabled) {
          color: var(--primary-color, #03a9f4);
          border-color: var(--primary-color, #03a9f4);
        }
        .btn-icon:disabled { opacity: 0.4; cursor: not-allowed; }
        .btn-icon.spinning { animation: ha-vision-spin 0.8s linear infinite; }
        @keyframes ha-vision-spin {
          from { transform: rotate(0deg); }
          to { transform: rotate(360deg); }
        }
        .preview-media {
          width: 100%;
          display: block;
        }
        .preview-live .preview-media img,
        .preview-live .preview-media .img-placeholder {
          aspect-ratio: 16 / 9;
        }
        .camera-previews {
          display: grid;
          grid-template-columns: 2fr 1fr;
          gap: 10px;
        }
        .preview-box {
          margin: 0;
          display: flex;
          flex-direction: column;
          gap: 4px;
        }
        .preview-box figcaption {
          font-size: 0.76rem;
          color: var(--secondary-text-color, #727272);
        }
        .preview-box img, .img-placeholder {
          width: 100%;
          aspect-ratio: 16 / 10;
          object-fit: cover;
          border-radius: 8px;
          display: block;
          background: var(--secondary-background-color, rgba(127, 127, 127, 0.12));
        }
        .preview-face img, .preview-face .img-placeholder {
          aspect-ratio: 1;
        }
        .img-placeholder {
          display: flex;
          align-items: center;
          justify-content: center;
          color: var(--secondary-text-color, #727272);
          font-size: 0.8rem;
          padding: 8px;
          text-align: center;
        }

        .switch-label {
          display: inline-flex;
          align-items: center;
          gap: 6px;
          font-size: 0.84rem;
          cursor: pointer;
        }
        .switch-label input { width: 18px; height: 18px; cursor: pointer; }

        .identify-box {
          border-top: 1px solid var(--divider-color, rgba(0, 0, 0, 0.1));
          padding-top: 10px;
          display: flex;
          flex-direction: column;
          gap: 6px;
        }
        .identify-title { font-size: 0.8rem; color: var(--secondary-text-color, #727272); font-weight: 600; }
        .identify-row { display: flex; align-items: center; gap: 8px; }
        .error-inline {
          background: rgba(219, 68, 55, 0.12);
          color: var(--error-color, #c62828);
          padding: 6px 10px;
          border-radius: 8px;
          font-size: 0.82rem;
        }

        .kv-row {
          display: flex;
          justify-content: space-between;
          gap: 12px;
          padding: 6px 0;
          border-bottom: 1px solid var(--divider-color, rgba(0, 0, 0, 0.08));
          font-size: 0.9rem;
        }
        .kv-row:last-child { border-bottom: none; }

        .empty-state {
          background: var(--card-background-color, #ffffff);
          border: 1px dashed var(--divider-color, rgba(0, 0, 0, 0.2));
          border-radius: 12px;
          padding: 32px 16px;
          text-align: center;
          color: var(--secondary-text-color, #727272);
          display: flex;
          flex-direction: column;
          align-items: center;
          gap: 12px;
        }

        .lightbox-backdrop {
          position: fixed;
          inset: 0;
          z-index: 200;
          background: rgba(0, 0, 0, 0.84);
          display: flex;
          align-items: center;
          justify-content: center;
          padding: 20px;
        }
        .lightbox-dialog {
          max-width: min(94vw, 1100px);
          max-height: 92vh;
          display: flex;
          flex-direction: column;
          gap: 10px;
        }
        .lightbox-header {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 16px;
          color: #ffffff;
        }
        .lightbox-caption {
          display: flex;
          flex-direction: column;
          gap: 2px;
          font-size: 0.94rem;
        }
        .lightbox-sub {
          font-size: 0.8rem;
          color: rgba(255, 255, 255, 0.72);
        }
        .lightbox-close {
          background: rgba(255, 255, 255, 0.16);
          border: none;
          color: #ffffff;
          width: 36px;
          height: 36px;
          border-radius: 50%;
          font-size: 24px;
          line-height: 1;
          cursor: pointer;
          display: inline-flex;
          align-items: center;
          justify-content: center;
          flex-shrink: 0;
        }
        .lightbox-close:hover {
          background: rgba(255, 255, 255, 0.28);
        }
        .lightbox-body {
          display: flex;
          align-items: center;
          justify-content: center;
        }
        .lightbox-body img {
          max-width: 92vw;
          max-height: 82vh;
          border-radius: 10px;
          object-fit: contain;
          background: #111111;
          box-shadow: 0 8px 32px rgba(0, 0, 0, 0.5);
        }

        .toast {
          position: fixed;
          bottom: 20px;
          right: 20px;
          max-width: min(440px, calc(100vw - 32px));
          padding: 12px 16px;
          border-radius: 10px;
          color: #ffffff;
          background: #323232;
          box-shadow: 0 4px 14px rgba(0, 0, 0, 0.25);
          z-index: 150;
          font-size: 0.9rem;
          line-height: 1.4;
        }
        .toast.success { background: var(--success-color, #2e7d32); }
        .toast.error { background: var(--error-color, #c62828); }

        @media (max-width: 600px) {
          main { padding: 12px; }
          .conn-banner { margin: 10px 12px 0; }
          .cameras-grid, .review-grid { grid-template-columns: 1fr; }
          .camera-previews { grid-template-columns: 1fr 1fr; }
        }
      </style>

      <header class="topbar">
        <div class="topbar-left">
          ${
            this._narrow
              ? `<button type="button" class="menu-btn" data-action="toggle-menu" aria-label="Menu">&#9776;</button>`
              : ""
          }
          <img class="brand-icon" src="/ha_vision_static/icon.png" alt="HA Vision" width="32" height="32" />
          <h1>${escapeHtml(t.title)}</h1>
        </div>
        <div class="topbar-right">
          <span class="conn-pill ${this._connected ? "ok" : ""}">
            <span class="conn-dot"></span>
            <span data-role="conn-label">${escapeHtml(
              this._connected ? t.connected : t.disconnected
            )}</span>
          </span>
          <button type="button" class="menu-btn" data-action="refresh" title="${escapeHtml(
            t.refresh
          )}" aria-label="${escapeHtml(t.refresh)}">&#8635;</button>
        </div>
      </header>

      <nav class="tabs" role="tablist">
        ${tabs
          .map(
            (tab) => `
              <button
                type="button"
                role="tab"
                aria-selected="${this._activeTab === tab.id ? "true" : "false"}"
                class="tab-btn ${this._activeTab === tab.id ? "active" : ""}"
                data-action="switch-tab"
                data-tab="${tab.id}"
              >
                ${escapeHtml(tab.label)}
                ${
                  tab.badge !== null
                    ? `<span class="tab-count">${escapeHtml(tab.badge)}</span>`
                    : ""
                }
              </button>
            `
          )
          .join("")}
      </nav>

      <div id="conn-banner-host"></div>

      <main>${contentHtml}</main>

      <div id="update-banner-host"></div>
      <div id="lightbox-host"></div>
      <div id="toast-host">${
        this._toast
          ? `<div class="toast ${escapeHtml(this._toast.kind)}" role="status">${escapeHtml(
              this._toast.message
            )}</div>`
          : ""
      }</div>
    `;

    this._renderConnBanner();
    this._renderUpdateBanner();
    this._renderLightbox();
    this._bindEvents();
  }

  _bindSingleImageError(img) {
    if (!img || img.classList.contains("brand-icon")) return;
    img.addEventListener("error", () => {
      const src = img.getAttribute("src") || "";
      const slot = img.closest("[data-slot]");
      if (slot) {
        this._evictImageCacheForSlot(slot);
      }
      const placeholder = document.createElement("div");
      placeholder.className = "img-placeholder";
      placeholder.textContent =
        slot?.dataset.slot === "snapshot"
          ? this._t.cameras.offlineNoPreview
          : this._t.cameras.noImage;
      img.replaceWith(placeholder);
      if (src.includes("/api/ha_vision/image/")) {
        this._triggerExpiredUrlRecovery();
      }
    });
  }

  _bindEvents() {
    const root = this.shadowRoot;

    // Image load fallback & zoomable lightbox clicks
    root.querySelectorAll("img").forEach((img) => {
      if (img.classList.contains("brand-icon")) return;
      this._bindSingleImageError(img);
      if (img.classList.contains("zoomable")) {
        this._attachZoomClick(
          img,
          img.dataset.lightboxCaption || img.alt || "",
          img.dataset.lightboxSubcaption || ""
        );
      }
    });

    // Click actions
    root.querySelectorAll("[data-action]").forEach((el) => {
      el.addEventListener("click", async (ev) => {
        const action = el.dataset.action;

        if (action === "toggle-menu") {
          this.dispatchEvent(
            new CustomEvent("hass-toggle-menu", { bubbles: true, composed: true })
          );
          return;
        }
        if (action === "refresh") {
          await this._loadAll();
          return;
        }
        if (action === "switch-tab") {
          const prevTab = this._activeTab;
          const nextTab = el.dataset.tab;
          this._activeTab = nextTab;
          this._confirmKey = null;
          this._hasPendingUpdate = false;
          if (prevTab === "cameras" && nextTab !== "cameras") {
            this._stopLiveSnapshotTimer();
            this._revokeAllLiveSnapshotBlobUrls();
          }
          this._render();
          this._syncLiveSnapshotTimer();
          if (this._activeTab === "review") {
            await this._loadFaces(true);
          } else if (this._activeTab === "cameras") {
            await this._refreshInfoOnly({ patchIfCameras: true });
          } else {
            await this._refreshInfoOnly();
          }
          return;
        }
        if (action === "refresh-snapshot") {
          await this._refreshCameraLiveSnapshot(el.dataset.cameraId);
          return;
        }
        if (action === "open-integration") {
          ev.preventDefault();
          this._navigateToIntegration();
          return;
        }
        if (action === "filter-faces") {
          this._faceStatusFilter = el.dataset.status;
          this._facesOffset = 0;
          this._selectedFaces.clear();
          this._confirmKey = null;
          await this._loadFaces(true);
          return;
        }
        if (action === "prev-faces-page") {
          this._facesOffset = Math.max(0, this._facesOffset - this._facesLimit);
          this._selectedFaces.clear();
          await this._loadFaces(true);
          return;
        }
        if (action === "next-faces-page") {
          if (this._facesOffset + this._facesLimit < this._facesTotal) {
            this._facesOffset += this._facesLimit;
            this._selectedFaces.clear();
            await this._loadFaces(true);
          }
          return;
        }
        if (action === "toggle-select-all") {
          const selectAll = this._selectedFaces.size !== this._faces.length;
          this._selectedFaces.clear();
          if (selectAll) {
            this._faces.forEach((f) => this._selectedFaces.add(f.id));
          }
          root.querySelectorAll(".face-select").forEach((cb) => {
            cb.checked = selectAll;
            cb.closest(".face-card")?.classList.toggle("selected", selectAll);
          });
          this._patchReviewSelectionDom();
          return;
        }
        if (action === "bulk-discard") {
          await this._bulkDiscardSelected();
          return;
        }
        if (action === "toggle-snap") {
          const fid = el.dataset.faceId;
          if (this._snapshotVisible.has(fid)) {
            this._snapshotVisible.delete(fid);
          } else {
            this._snapshotVisible.add(fid);
          }
          this._patchFaceSnapshotInPlace(fid);
          return;
        }
        if (action === "confirm-face") {
          await this._assignFace(el.dataset.faceId, {
            personId: el.dataset.personId,
          });
          return;
        }
        if (action === "assign-face") {
          const card = el.closest(".face-card");
          const select = card?.querySelector(".assign-select");
          if (!select?.value) {
            this._showToast(this._t.review.needPerson, "error");
            return;
          }
          await this._assignFace(el.dataset.faceId, { personId: select.value });
          return;
        }
        if (action === "new-person-face") {
          const card = el.closest(".face-card");
          const input = card?.querySelector(".new-person-input");
          const name = (input?.value || "").trim();
          if (!name) {
            this._showToast(this._t.review.needNewName, "error");
            return;
          }
          await this._assignFace(el.dataset.faceId, { newPersonName: name });
          return;
        }
        if (action === "discard-face") {
          await this._discardFace(el.dataset.faceId);
          return;
        }
        if (action === "delete-face") {
          this._setConfirmKey(`delete-face:${el.dataset.faceId}`);
          return;
        }
        if (action === "confirm-delete-face") {
          await this._deleteFace(el.dataset.faceId);
          return;
        }
        if (action === "cancel-inline-confirm") {
          this._setConfirmKey(null);
          return;
        }
        if (action === "toggle-samples") {
          const pid = el.dataset.personId;
          if (this._expandedPeople.has(pid)) {
            this._expandedPeople.delete(pid);
            this._render();
          } else {
            this._expandedPeople.add(pid);
            await this._loadSamples(pid, true);
          }
          return;
        }
        if (action === "edit-person") {
          this._editingPersonId = el.dataset.personId;
          this._confirmKey = null;
          this._render();
          return;
        }
        if (action === "cancel-edit-person") {
          this._editingPersonId = null;
          this._render();
          return;
        }
        if (action === "delete-person") {
          this._setConfirmKey(`delete-person:${el.dataset.personId}`);
          return;
        }
        if (action === "confirm-delete-person") {
          const person = this._persons.find((p) => p.id === el.dataset.personId);
          if (person) await this._deletePerson(person);
          return;
        }
        if (action === "toggle-train-camera") {
          const pid = el.dataset.personId;
          this._trainCameraPersonId =
            this._trainCameraPersonId === pid ? null : pid;
          this._render();
          return;
        }
        if (action === "capture-sample") {
          const card = el.closest(".person-card");
          const select = card?.querySelector(".capture-camera-select");
          await this._captureSample(el.dataset.personId, select?.value || "");
          return;
        }
        if (action === "delete-sample") {
          this._setConfirmKey(`delete-sample:${el.dataset.sampleId}`);
          return;
        }
        if (action === "confirm-delete-sample") {
          await this._deleteSample(el.dataset.personId, el.dataset.sampleId);
          return;
        }
        if (action === "toggle-add-camera") {
          this._showAddCameraForm = !this._showAddCameraForm;
          if (!this._showAddCameraForm) {
            this._addCameraDraft = {};
          }
          this._render();
          return;
        }
        if (action === "set-camera-source") {
          const next = el.dataset.sourceType === "ha_camera" ? "ha_camera" : "rtsp";
          if (this._addCameraSourceType !== next) {
            const form = root.getElementById("add-camera-form");
            if (form) {
              const fd = new FormData(form);
              this._addCameraDraft = {
                ...this._addCameraDraft,
                name: String(fd.get("name") || ""),
                fps: String(fd.get("fps") || "2.0"),
                face_fps: String(fd.get("face_fps") || "5.0"),
                detect_url:
                  fd.get("detect_url") !== null
                    ? String(fd.get("detect_url") || "")
                    : this._addCameraDraft.detect_url || "",
                record_url:
                  fd.get("record_url") !== null
                    ? String(fd.get("record_url") || "")
                    : this._addCameraDraft.record_url || "",
                camera_entity_select:
                  fd.get("camera_entity_select") !== null
                    ? String(fd.get("camera_entity_select") || "")
                    : this._addCameraDraft.camera_entity_select || "",
                camera_entity_manual:
                  fd.get("camera_entity_manual") !== null
                    ? String(fd.get("camera_entity_manual") || "")
                    : this._addCameraDraft.camera_entity_manual || "",
              };
            }
            this._addCameraSourceType = next;
            this._render();
          }
          return;
        }
        if (action === "identify-camera") {
          await this._identifyCamera(el.dataset.cameraId);
        }
      });
    });

    // Face selection checkboxes (in-place update, never destroys Shadow DOM!)
    root.querySelectorAll(".face-select").forEach((cb) => {
      cb.addEventListener("change", () => {
        const fid = cb.dataset.faceId;
        if (cb.checked) {
          this._selectedFaces.add(fid);
        } else {
          this._selectedFaces.delete(fid);
        }
        cb.closest(".face-card")?.classList.toggle("selected", cb.checked);
        this._patchReviewSelectionDom();
      });
    });

    // Create person form
    const createForm = root.getElementById("create-person-form");
    if (createForm) {
      createForm.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const fd = new FormData(createForm);
        const ok = await this._createPerson(
          fd.get("name"),
          fd.get("person_entity_id")
        );
        if (ok) createForm.reset();
      });
    }

    // Edit person forms
    root.querySelectorAll(".edit-person-form").forEach((form) => {
      form.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const fd = new FormData(form);
        await this._updatePerson(
          form.dataset.personId,
          fd.get("name"),
          fd.get("person_entity_id")
        );
      });
    });

    // Add camera form
    const addCameraForm = root.getElementById("add-camera-form");
    if (addCameraForm) {
      addCameraForm.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const fd = new FormData(addCameraForm);
        await this._addCamera(fd);
      });
    }

    // File upload inputs
    root.querySelectorAll(".upload-input").forEach((input) => {
      input.addEventListener("change", async () => {
        const file = input.files?.[0];
        if (file) {
          await this._uploadSample(input.dataset.personId, file);
        }
        input.value = "";
      });
    });

    // Camera enable/disable toggles
    root.querySelectorAll(".camera-toggle").forEach((toggle) => {
      toggle.addEventListener("change", async () => {
        await this._toggleCamera(toggle.dataset.cameraId, toggle.checked);
      });
    });
  }
}

if (!customElements.get("ha-vision-panel")) {
  customElements.define("ha-vision-panel", HaVisionPanel);
}
