"""Short-lived WASAPI streams, kept open only during one push."""
import threading
import time
import numpy as np
import sounddevice as sd
from app.models import task


def microphones():
    api = next((h for h in sd.query_hostapis() if h['name']=='Windows WASAPI'), None)
    if api is None:
        api = sd.query_hostapis(sd.default.hostapi)
    default = api['default_input_device']
    result = []
    for i in sorted(api['devices'],key=lambda x:x!=default):
        dev = sd.query_devices(i)
        if dev['max_input_channels']:
            result.append((dev['name'],i,int(dev['default_samplerate']),min(2,dev['max_input_channels'])))
    return result


class Capture:
    gate = threading.Lock()

    def __init__(self, device, ready, complete, failure):
        self.release = threading.Event()
        self.blocks = []
        self.level = 0.
        self.started = time.monotonic()
        self.worker = task(self.listen,device,ready,complete,failure)

    def callback(self, data, frames, times, status):
        if not self.release.is_set():
            self.blocks.append(data.copy())
            self.level = min(1., max(self.level*.83,float(np.max(np.abs(data)))*6))

    def listen(self, device, ready, complete, failure):
        try:
            if not device:
                failure('В Windows нет доступного микрофона.')
                return
            _, index, rate, channels = device
            with self.gate:
                if self.release.is_set():
                    complete(np.zeros(0),rate)
                    return
                with sd.InputStream(device=index, samplerate=rate, channels=channels, dtype='float32',
                                    callback=self.callback, latency='low') as stream:
                    if not self.release.is_set():
                        ready()
                    if not self.release.wait(45):
                        self.release.set()
                        failure('Лимит 45 секунд. Отпусти кнопку и начни заново.')
                        return
                    stream.abort()
            x = np.concatenate(self.blocks) if self.blocks else np.zeros(0)
            self.blocks.clear()
            complete(x,rate)
        except Exception:
            failure('Не удалось открыть микрофон. Проверь устройство и доступ в Windows.')

    def stop(self):
        self.release.set()
