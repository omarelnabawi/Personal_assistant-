# Bundled browser libraries

Served by the assistant so that the camera, hands and 3D object work without the internet. Do not edit
these files. `SHA256SUMS` is checked by `tests/test_jarvis_web.py`.

| Folder | What | Version | Source | Licence |
|---|---|---|---|---|
| `mediapipe` | `@mediapipe/tasks-vision` (SIMD build; source-map comment removed) | 0.10.14 | npm | Apache-2.0 |
| `mediapipe` | `hand_landmarker_lite.task`: Google's light hand model, repacked by `scripts/build_hand_model.py` (weights unchanged) | lite | storage.googleapis.com/mediapipe-assets and mediapipe-models | Apache-2.0 |
| `mediapipe` | `face_detector.tflite` (BlazeFace short range) | float16/1 | storage.googleapis.com/mediapipe-models | Apache-2.0 |
| `three` | `three.min.js` | 0.128.0 (r128) | npm | MIT |
| `alexandria` | Alexandria font, Arabic and Latin | v6 | Google Fonts | OFL-1.1 |
