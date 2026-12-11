"""On-demand Windows microphone capture. Captures only while opt-in is active.

SoundCard and numpy are imported lazily, so the idle agent uses no audio devices.
"""
from io import BytesIO
import wave

SAMPLE_RATE = 24000
BLOCK_FRAMES = 4800  # 200ms, mono, ~9.6kB PCM per response


def encode_wav(samples):
    """Convert float32 numpy samples to a small 16-bit mono WAV chunk."""
    import numpy as np
    data = np.asarray(samples, dtype=np.float32)
    if data.ndim == 2:
        data = data.mean(axis=1)
    if data.ndim != 1:
        raise ValueError('Expected mono or stereo audio')
    pcm = (np.clip(data, -1.0, 1.0) * 32767).astype('<i2')
    buffer = BytesIO()
    with wave.open(buffer, 'wb') as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SAMPLE_RATE)
        out.writeframes(pcm.tobytes())
    return buffer.getvalue()


def recorder():
    """Open the default Windows microphone."""
    import soundcard as sc
    microphone = sc.default_microphone()
    if microphone is None or getattr(microphone, 'isloopback', False):
        raise RuntimeError('No default Windows microphone is available')
    return microphone.recorder(samplerate=SAMPLE_RATE, blocksize=BLOCK_FRAMES)
