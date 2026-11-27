"""Windows stand-ins for the POSIX signal calls of the SimuHome simulator launcher.

``ami_agents/environment/integration/SimuHome/sim_launcher.py`` blocks SIGTERM / SIGINT
with ``signal.pthread_sigmask`` and waits for them with ``signal.sigwaitinfo`` so it can log
who terminated the simulator on the shared Linux nodes. Neither call exists on Windows, so
the launcher exits at once there. The launcher is not changed (the worker is off limits for
this work); ``graph_dump`` puts this folder first on ``PYTHONPATH`` of the worker it starts,
Python imports this module at start-up, and the launcher then runs on Windows with no
signal diagnostics (a Windows ``terminate()`` is not a signal anyway).

Only imported through ``graph_dump`` on a platform that lacks the calls; on Linux the real
ones are present and nothing is replaced.
"""
import signal
import threading

if not hasattr(signal, "pthread_sigmask"):
    signal.SIG_BLOCK = getattr(signal, "SIG_BLOCK", 0)
    signal.pthread_sigmask = lambda how, mask: set()

if not hasattr(signal, "sigwaitinfo"):
    def _wait_forever(_signals):
        """Stand-in for ``sigwaitinfo``: no signal is ever delivered this way on Windows."""
        threading.Event().wait()

    signal.sigwaitinfo = _wait_forever
