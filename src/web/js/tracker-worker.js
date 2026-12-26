// Hand and face detection, off the main thread so a slow detector never
// freezes the picture.  Classic worker: MediaPipe loads its runtime with
// importScripts.  Frames arrive as bitmaps and are closed after use.
let hands, face, clock = 0, faceAt = 0;

self.onmessage = async ({ data }) => {
  try {
    if (data.init) {
      const base = new URL('../vendor/mediapipe/', self.location.href).href;
      const vision = await import(`${base}vision_bundle.mjs`);
      const files = { wasmLoaderPath: `${base}vision_wasm_internal.js`, wasmBinaryPath: `${base}vision_wasm_internal.wasm` };
      const options = (model) => ({ baseOptions: { modelAssetPath: base + model, delegate: 'CPU' }, runningMode: 'VIDEO' });
      hands = await vision.HandLandmarker.createFromOptions(files, { ...options('hand_landmarker_lite.task'), numHands: data.hands });
      if (data.hands === 2) face = await vision.FaceDetector.createFromOptions(files, options('face_detector.tflite'));
      self.postMessage({ ready: true });
      return;
    }
    const { frame, time } = data;
    clock = Math.max(performance.now(), clock + 1);
    const found = hands.detectForVideo(frame, clock);
    const result = { time, hands: found.landmarks, world: found.worldLandmarks, sides: found.handedness.map((h) => h[0]?.categoryName) };
    if (face && clock - faceAt >= 250) {
      faceAt = clock;
      const box = face.detectForVideo(frame, clock).detections[0]?.boundingBox;
      result.face = box ? { x: box.originX / frame.width, y: box.originY / frame.height, w: box.width / frame.width, h: box.height / frame.height } : null;
    }
    frame.close();
    self.postMessage(result);
  } catch (error) {
    self.postMessage({ error: String(error) });
  }
};
