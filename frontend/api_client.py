import os
import requests

API_URL = os.getenv("FINANCE_API_URL", "http://127.0.0.1:8000")

class APIError(Exception):
    pass

# отправка запроса к backend
def api_request(method: str, endpoint: str, **kwargs):
    try:
        response = requests.request(method, f"{API_URL}{endpoint}", timeout=60, **kwargs)
    except requests.ConnectionError:
        raise APIError("Не удалось подключиться к серверу. Проверьте запуск FastAPI")
    except requests.Timeout:
        raise APIError("Сервер слишком долго не отвечает")
    except requests.RequestException as error:
        raise APIError(str(error))

    try:
        data = response.json()
    except ValueError:
        raise APIError(f"Некорректный ответ сервера: {response.status_code}")
    if not response.ok:
        detail = data.get("detail", "Ошибка сервера") if isinstance(data, dict) else data
        raise APIError(f"Ошибка {response.status_code}: {detail}")
    return data