"""State shared between the capture loop and the web server."""
from __future__ import annotations

import queue
import threading
from pathlib import Path

from .config import Config, apply_update, save_config
from .store import DetectionStore


class Runtime:
	def __init__(self, cfg: Config, config_path: Path, store: DetectionStore):
		self.cfg = cfg
		self.config_path = Path(config_path)
		self.store = store
		self.status = {"fps": 0.0, "objects": 0, "dropped": 0}
		self._lock = threading.Lock()
		self._frame = threading.Condition()
		self._jpeg = b""
		self._seq = 0
		self._version = 0
		self._subs: set[queue.Queue] = set()

	@property
	def config_version(self) -> int:
		return self._version

	def update_config(self, update: dict) -> Config:
		with self._lock:
			new = apply_update(self.cfg, update)
			save_config(new, self.config_path)
			self.cfg = new
			self._version += 1
			return new

	def set_jpeg(self, data: bytes) -> None:
		with self._frame:
			self._jpeg = data
			self._seq += 1
			self._frame.notify_all()

	def wait_jpeg(self, last_seq: int, timeout: float) -> tuple[int, bytes]:
		with self._frame:
			self._frame.wait_for(lambda: self._seq != last_seq, timeout)
			return self._seq, self._jpeg

	def publish(self, kind: str, data: dict) -> None:
		with self._lock:
			subs = list(self._subs)
		for q in subs:
			try:
				q.put_nowait((kind, data))
			except queue.Full:
				pass  # a stalled viewer misses events rather than blocking capture

	def subscribe(self) -> queue.Queue:
		q: queue.Queue = queue.Queue(maxsize=100)
		with self._lock:
			self._subs.add(q)
		return q

	def unsubscribe(self, q: queue.Queue) -> None:
		with self._lock:
			self._subs.discard(q)
