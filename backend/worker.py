"""Worker dedicado da fila de tarefas da farm."""
import os
import time

from app import init_db, process_next_task


def main() -> None:
    init_db()
    interval = float(os.getenv("DROIDPULSE_WORKER_POLL_SECONDS", "2"))
    while True:
        try:
            if not process_next_task():
                time.sleep(interval)
        except Exception as exc:  # mantém o worker vivo e visível no log
            print(f"[droidpulse-worker] erro: {exc}", flush=True)
            time.sleep(interval)


if __name__ == "__main__":
    main()
