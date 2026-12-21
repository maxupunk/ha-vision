"""Computer-vision core of HA Vision (person detection, face quality, best-shot, recognition)."""

from ha_vision_engine.vision.bestshot import (
    BestShotCandidate,
    BestShotSelector,
    RecognitionCooldown,
)
from ha_vision_engine.vision.engine import VisionEngine
from ha_vision_engine.vision.motion import MotionPrefilter
from ha_vision_engine.vision.occupancy import OccupancyTracker, OccupancyUpdate
from ha_vision_engine.vision.protocols import (
    FaceDetection,
    FaceDetector,
    FaceEmbedder,
    FrameReader,
    FrameReaderFactory,
    PersonDetection,
    PersonDetector,
)
from ha_vision_engine.vision.quality import (
    check_landmark_geometry,
    compute_eye_tenengrad,
    compute_face_motion,
    compute_pose,
    compute_pose_3d,
    compute_quality_score,
    compute_sharpness,
    evaluate_face_quality,
)
from ha_vision_engine.vision.recognition import FaceIndex
from ha_vision_engine.vision.stream import FFmpegFrameReader, FFmpegFrameReaderFactory

__all__ = [
    "BestShotCandidate",
    "BestShotSelector",
    "FFmpegFrameReader",
    "FFmpegFrameReaderFactory",
    "FaceDetection",
    "FaceDetector",
    "FaceEmbedder",
    "FaceIndex",
    "FrameReader",
    "FrameReaderFactory",
    "MotionPrefilter",
    "OccupancyTracker",
    "OccupancyUpdate",
    "PersonDetection",
    "PersonDetector",
    "RecognitionCooldown",
    "VisionEngine",
    "check_landmark_geometry",
    "compute_eye_tenengrad",
    "compute_face_motion",
    "compute_pose",
    "compute_pose_3d",
    "compute_quality_score",
    "compute_sharpness",
    "evaluate_face_quality",
]
