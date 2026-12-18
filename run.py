import subprocess
import sys
import time
from pathlib import Path
import requests

BASE_DIR = Path(__file__).resolve().parent

# ожидание запуска backend
def wait_for_backend(backend):
    for _ in range(60):
        if backend.poll() is not None:
            raise RuntimeError("Не удалось запустить backend")
        try:
            response = requests.get("http://127.0.0.1:8000/health", timeout=1)
            if response.status_code == 200:
                return
        except requests.RequestException:
            pass
        time.sleep(0.5)
    raise RuntimeError("Backend не отвечает")

# остановка процесса
def stop_process(process):
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()

def main():
    backend = None
    frontend = None
    try:
        backend = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.main:app"],
            cwd=BASE_DIR
        )
        wait_for_backend(backend)

        frontend = subprocess.Popen(
            [sys.executable, "-m", "streamlit", "run", "frontend/app.py",
             "--server.address", "127.0.0.1"],
            cwd=BASE_DIR
        )

        while backend.poll() is None and frontend.poll() is None:
            time.sleep(1)

    except KeyboardInterrupt:
        print("Завершение работы приложения...")
    finally:
        stop_process(frontend)
        stop_process(backend)

if __name__ == "__main__":
    main()