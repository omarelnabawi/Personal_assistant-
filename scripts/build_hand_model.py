"""Rebuild src/web/vendor/mediapipe/hand_landmarker_lite.task.

Google publishes the light hand model without the description that MediaPipe Tasks
needs.  This copies the description from the full model, whose inputs and outputs
are the same, and packs the light model with the full bundle's palm detector.  No
weights are changed.

Needs ``flatbuffers``, ``numpy`` and ``ai-edge-litert`` (Linux), for this script only:

    python scripts/build_hand_model.py hand_landmarker.task hand_landmark_lite.tflite OUTPUT

Sources, under https://storage.googleapis.com/ :
    mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task
    mediapipe-assets/hand_landmark_lite.tflite
"""

from __future__ import annotations

import hashlib
import io
import sys
import zipfile
from pathlib import Path

FULL_SHA256 = "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1"
LITE_SHA256 = "d7fde8ac11f8ce03f8663775bfc323f4fc9f2a38062b4f4efa142874ef5b2a48"
DETECTOR, LANDMARKS = "hand_detector.tflite", "hand_landmarks_detector.tflite"


def _read(path: str, digest: str) -> bytes:
    data = Path(path).read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise SystemExit(f"{path} is not the reviewed file")
    return data


def build(full_task: bytes, lite: bytes) -> bytes:
    import flatbuffers
    from ai_edge_litert import schema_py_generated as schema

    def load(data: bytes):
        return schema.ModelT.InitFromObj(schema.Model.GetRootAsModel(data, 0))

    def add(archive: zipfile.ZipFile, name: str, data: bytes) -> None:
        archive.writestr(zipfile.ZipInfo(name), data)  # fixed date: same output each time

    bundle = zipfile.ZipFile(io.BytesIO(full_task))
    full_bytes = bundle.read(LANDMARKS)
    full, model = load(full_bytes), load(lite)
    entry = next(m for m in full.metadata if m.name in (b"TFLITE_METADATA", "TFLITE_METADATA"))
    description = schema.BufferT()
    description.data = full.buffers[entry.buffer].data
    model.buffers.append(description)
    entry.buffer = len(model.buffers) - 1
    model.metadata = [*(model.metadata or []), entry]

    builder = flatbuffers.Builder(1 << 22)
    builder.Finish(model.Pack(builder), b"TFL3")
    packed = io.BytesIO(bytes(builder.Output()))
    with (
        zipfile.ZipFile(io.BytesIO(full_bytes)) as labels,
        zipfile.ZipFile(packed, "a") as target,
    ):
        for name in labels.namelist():
            add(target, name, labels.read(name))

    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_STORED) as target:
        add(target, DETECTOR, bundle.read(DETECTOR))
        add(target, LANDMARKS, packed.getvalue())
    return output.getvalue()


if __name__ == "__main__":
    full_path, lite_path, output_path = sys.argv[1:]
    Path(output_path).write_bytes(build(_read(full_path, FULL_SHA256), _read(lite_path, LITE_SHA256)))
