"""
Stage F Perception, Mesh Conditioning, Camera Registration & Conditioned Material Field Adapters
(`mixer_architect.perception`).
"""

from mixer_architect.perception.camera_registration import (
    orient_and_ground_mesh_upright,
)
from mixer_architect.perception.mesh_conditioning import (
    ConditionedMeshArtifact,
    condition_uploaded_mesh,
)
from mixer_architect.perception.segmentation import (
    SegmentationResult,
    extract_foreground_coverage_matte,
)

__all__ = [
    "ConditionedMeshArtifact",
    "SegmentationResult",
    "condition_uploaded_mesh",
    "extract_foreground_coverage_matte",
    "orient_and_ground_mesh_upright",
]
