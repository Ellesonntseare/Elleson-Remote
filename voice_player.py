"""Opt-in short voice announcement playback for Windows. No microphone capture."""
import threading

class VoicePlayer:
    def __init__(self):
        self.closed=threading.Event()
        self.busy=threading.Lock()

    def play(self, wav_bytes):
        if self.closed.is_set() or not self.busy.acquire(blocking=False):return
        def worker():
            try:
                import winsound
                if not self.closed.is_set():
                    # Memory playback is synchronous, so play on a daemon worker.
                    winsound.PlaySound(wav_bytes,winsound.SND_MEMORY|winsound.SND_NODEFAULT)
            except (OSError, RuntimeError):pass
            finally:self.busy.release()
        threading.Thread(target=worker,daemon=True,name='EllesonVoiceAnnouncement').start()

    def close(self):
        self.closed.set()
