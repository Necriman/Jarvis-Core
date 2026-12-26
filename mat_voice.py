"""Локальный синтез Mat-TTS v1, ONNX INT8 + Vocos. Веса matreek/mat-tts-v1, CC BY-NC-SA 4.0."""
import json
import re
import textwrap

import numpy as np

import config

ROOT = config.BASE_DIR / "models" / "mat-tts-v1"
FILES = ("voice.json", "stress.tsv", "encoder_int8.onnx", "flow_int8.onnx", "vocos.onnx")


class MatVoice:
    def __init__(self):
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 4
        opts.add_session_config_entry("session.intra_op.allow_spinning", "0")

        def network(name):
            return ort.InferenceSession(str(ROOT / name), opts, providers=["CPUExecutionProvider"])

        self.meta = json.loads((ROOT / "voice.json").read_text(encoding="utf-8"))
        self.encoder, self.flow, self.vocoder = (network(name) for name in FILES[2:])
        with (ROOT / "stress.tsv").open(encoding="utf-8") as src:
            self.stress = dict(line.rstrip().split("\t", 1) for line in src if "\t" in line.rstrip())
        self.stress.update({"джарвис": "дж+арвис", "готово": "гот+ово", "принял": "пр+инял",
                            "до": "до", "по": "по", "на": "на", "за": "за"})
        self.voices = {s["key"]: np.array([self.meta["speaker_embeddings"][s["id"]]], dtype="f")
                       for s in self.meta["speakers"]}

    def _sentence(self, line, cond, speed, steps):
        tokens = self.meta["tokens"]
        marked = re.sub(r"[а-яё+]+", lambda m: self.stress.get(m[0], m[0]), line)
        seq = [1]
        for c in marked:
            if c in tokens:
                seq.extend((tokens[c], 1))
        encoded, duration = self.encoder.run(None, {
            "ids": np.array([seq], dtype="int64"), "lengths": np.array([len(seq)], dtype="int64"), "cond": cond,
        })
        repeat = np.clip(np.ceil(np.exp(duration[0, 0])/speed), 1, 120).astype(int)
        n = int(repeat.sum())
        if not 1 <= n <= 3000:
            raise ValueError("Слишком длинная фраза для Mat-TTS")
        expanded = np.repeat(encoded, repeat, axis=-1)
        # Подбор длины для двух понижений разрешения в декодере.
        target = np.pad(expanded, ((0, 0), (0, 0), (0, -n % 4)))
        mask = (np.arange(target.shape[-1]) < n).astype("f")[None,None,:]
        x = np.random.default_rng(42).standard_normal(target.shape, dtype="f") * np.float32(0.78)
        feed = {"mask": mask, "mu": target, "cond": cond}
        for i in range(steps):
            feed.update(noise=x, time=np.array([i/steps], dtype="f"))
            x += self.flow.run(None, feed)[0] / steps
        mel = x[:, :, :n] * self.meta["mel_std"] + self.meta["mel_mean"]
        return self.vocoder.run(None, {"mel": mel})[0].reshape(-1)

    def render(self, text, voice, *, speed=1.03, steps=8):
        clean = text.lower().replace("-", "—").replace("…", ".")
        rate = self.meta["sample_rate"]
        parts = []
        for sentence in re.split(r"(?<=[.!?])\s+", clean):
            for line in textwrap.wrap(sentence, width=145):
                if not re.search("[а-яё]", line):
                    continue
                if parts:
                    parts.append(np.zeros(round(rate * 0.12), dtype="f"))
                parts.append(self._sentence(line, self.voices[voice], speed, steps))
        audio = np.concatenate(parts) if parts else np.empty(0, dtype="f")
        peak = float(np.max(np.abs(audio), initial=0))
        if peak:
            audio *= min(1.8, 0.94/peak)
        return audio, rate
