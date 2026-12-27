import json
import re
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from urllib.parse import urlsplit

from .tasks import decode


class ProviderError(RuntimeError):
    pass


@dataclass(frozen=True)
class ModelCall:
    system: str
    payload: dict
    purpose: str
    temperature: float = 0.15
    max_tokens: int = 4096
    expects_json: bool = True
    json_mode: bool = True


@dataclass(frozen=True)
class ModelResult:
    content: str
    tokens: int | None = None
    truncated: bool = False

    def json(self):
        if self.truncated:
            raise ProviderError("Model output limit reached")
        raw = self.content.strip()
        if raw.startswith(chr(96) * 3):
            raw = re.sub(r"^\x60{3}(?:json)?\s*|\s*\x60{3}$", "", raw)
        try:
            result = decode(raw)
        except ValueError:
            raise ProviderError("Invalid model response") from None
        if not isinstance(result, dict):
            raise ProviderError("Expected an object")
        return result


class Chat:
    def __init__(self, endpoint, model, credential=""):
        self.endpoint = urlsplit(endpoint)
        if (
            self.endpoint.scheme not in {"http", "https"}
            or not self.endpoint.hostname
            or self.endpoint.username is not None
            or self.endpoint.fragment
            or self.endpoint.query
        ):
            raise ValueError(
                "Specify a chat completions endpoint without credentials or parameters"
            )
        if self.endpoint.port == 0:
            raise ValueError("Invalid port")
        self.model = model
        self.headers = {"Content-Type": "application/json"}
        if credential:
            if self.endpoint.scheme != "https":
                raise ValueError("Authentication requires HTTPS")
            self.headers["Authorization"] = "Bearer " + credential

    def __call__(self, call):
        request = {
            "model": self.model,
            "temperature": call.temperature,
            "max_tokens": call.max_tokens,
            "messages": [
                {"role": "system", "content": call.system},
                {"role": "user", "content": json.dumps(call.payload, ensure_ascii=False)},
            ],
        }
        if call.expects_json and call.json_mode:
            request["response_format"] = {"type": "json_object"}
        target = self.endpoint
        transport = HTTPSConnection if target.scheme == "https" else HTTPConnection
        connection = transport(target.hostname, target.port, timeout=180)
        try:
            connection.request(
                "POST", target.path or "/", json.dumps(request).encode(), self.headers
            )
            response = connection.getresponse()
            if response.status != 200:
                raise ProviderError(f"Model request failed ({response.status})")
            data = json.loads(response.read())
            choice = data["choices"][0]
            content = choice["message"]["content"]
            truncated = choice.get("finish_reason") == "length"
            if not isinstance(content, str) or (not content.strip() and not truncated):
                raise ProviderError("Empty model output")
            total = (data.get("usage") or {}).get("total_tokens")
            return ModelResult(
                content, total if type(total) is int and total >= 0 else None, truncated
            )
        except (
            OSError,
            HTTPException,
            TypeError,
            ValueError,
            KeyError,
            IndexError,
            AttributeError,
        ):
            raise ProviderError("Model connection or response error") from None
        finally:
            connection.close()
