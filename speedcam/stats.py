"""Frame rate and dropped-frame counting from sensor timestamps."""
from __future__ import annotations

from collections import deque


class FrameStats:
	def __init__(self, target_fps: int):
		self.dropped = 0
		self.dropped_busy = 0  # of those, frames lost while a car was in view
		self._times: deque[int] = deque()
		self._last: int | None = None
		self.set_target(target_fps)

	def set_target(self, fps: int) -> None:
		self.frame_ns = 1e9 / fps

	def update(self, t_ns: int, busy: bool = False) -> None:
		"""busy: a tracked object was in view when the gap since the last frame began."""
		if self._last is not None:
			gap = t_ns - self._last
			if gap > 1.5 * self.frame_ns:
				lost = round(gap / self.frame_ns) - 1
				self.dropped += lost
				if busy:
					self.dropped_busy += lost
		self._last = t_ns
		self._times.append(t_ns)
		while self._times[0] < t_ns - 1_000_000_000:
			self._times.popleft()

	@property
	def fps(self) -> float:
		if len(self._times) < 2 or self._times[-1] == self._times[0]:
			return 0.0
		return (len(self._times) - 1) * 1e9 / (self._times[-1] - self._times[0])
