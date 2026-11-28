"""Serial worker. Owns the port and lives in its own QThread, so the UI never blocks."""
import threading
import time

import serial
from PySide6.QtCore import QObject, Signal, Slot

from .protocol import BAUD, TX_HEADER, RX_HEADER, RX_LEN, RX_TIMEOUT_S

SERIAL_FACTORY = serial.Serial          # swapped by the test bench; never faked in the app


class ProtocolError(Exception):
    def __init__(self, msg, kind='protocol'):
        super().__init__(msg)
        self.kind = kind


class SerialLink(QObject):
    """Owns the serial port. Lives in a QThread; every slot runs off the GUI thread."""
    opened = Signal(str)
    closed = Signal(str)
    sent = Signal(object)            # emitted right after the frame is really written
    transaction = Signal(object)
    batchProgress = Signal(int, int)
    batchFinished = Signal(object)

    def __init__(self):
        super().__init__()
        self._ser = None
        self._port = None
        self.stop_event = threading.Event()

    def close_quiet(self):
        try:
            if self._ser is not None:
                self._ser.close()
        except Exception:
            pass
        self._ser = None

    @Slot(str)
    def open_port(self, port: str):
        self.close_quiet()
        try:
            ser = SERIAL_FACTORY(port, BAUD, bytesize=8, parity='N', stopbits=1,
                                 timeout=RX_TIMEOUT_S, write_timeout=1.0)
            time.sleep(0.12)
            ser.reset_input_buffer()
            self._ser, self._port = ser, port
            self.opened.emit(port)
        except (OSError, ValueError, serial.SerialException) as e:
            hint = ' Is another program (terminal, old dashboard) holding the port?' \
                if 'denied' in str(e).lower() or 'busy' in str(e).lower() else ''
            self.closed.emit(f'Could not open {port}: {e}.{hint}')

    @Slot()
    def close_port(self):
        was = self._ser is not None
        self.close_quiet()
        if was:
            self.closed.emit('Disconnected by user')

    def _transact(self, a, b) -> dict:
        packet = bytes([TX_HEADER] + [v & 0xFF for v in a + b])
        out = {'tx': packet, 'rx': b'', 'ok': False, 'port': self._port,
               'status': None, 'actual': None, 'rtt_ms': None, 'error': '', 'kind': ''}
        if self._ser is None:
            out.update(error='Serial port is not open.', kind='link')
            return out
        try:
            self._ser.reset_input_buffer()
            t0 = time.perf_counter()
            self._ser.write(packet)
            self._ser.flush()
            self.sent.emit(packet)
            rx = self._ser.read(RX_LEN)
            elapsed = (time.perf_counter() - t0) * 1000
            out['rx'] = bytes(rx)
            if len(rx) != RX_LEN:
                raise ProtocolError(f'Timeout: expected {RX_LEN} response bytes, received {len(rx)}. '
                                    'Check the port and that the DOT4 bitstream is programmed.', 'timeout')
            if rx[0] != RX_HEADER:
                raise ProtocolError(f'Bad response header 0x{rx[0]:02X} (expected 0x5A).')
            out['status'] = rx[1]
            if rx[1] != 0:
                raise ProtocolError(f'FPGA reported a CPU fault (status 0x{rx[1]:02X}).', 'fault')
            out['actual'] = int.from_bytes(rx[2:6], 'little', signed=True)
            out['rtt_ms'] = elapsed
            out['ok'] = True
        except ProtocolError as e:
            out.update(error=str(e), kind=e.kind)
            time.sleep(0.05)
            try:
                self._ser.reset_input_buffer()      # re-synchronise before the next frame
            except Exception:
                pass
        except (OSError, serial.SerialException) as e:
            out.update(error=f'Serial link lost: {e}', kind='link')
            self.close_quiet()
            self.closed.emit(f'Link lost: {e}')
        return out

    @Slot(object)
    def run_single(self, job: dict):
        res = self._transact(job['a'], job['b'])
        res.update(job)
        self.transaction.emit(res)

    @Slot(object)
    def run_batch(self, job: dict):
        self.stop_event.clear()
        vectors = job['vectors']
        n, done = len(vectors), 0
        for i, (a, b) in enumerate(vectors):
            if self.stop_event.is_set():
                break
            res = self._transact(a, b)
            res.update({'a': a, 'b': b, 'mode': 'regression'})
            self.transaction.emit(res)
            done = i + 1
            self.batchProgress.emit(done, n)
            if res['kind'] == 'link':
                break
        self.batchFinished.emit({'done': done, 'total': n, 'stopped': self.stop_event.is_set()})
