import base64
import binascii
import io
import json
import re
import warnings

from PIL import Image, UnidentifiedImageError

from aaby.contracts import Screenshot
from aaby.errors import AgentError


_SECRET_KEY = re.compile(
    r"(?i)(?:password|passwd|pwd|secret|clientsecret|token|accesstoken|refreshtoken|"
    r"apikey|authorization|cookie|setcookie|privatekey|credentials)"
)


def redact_data(value):
    """Clean structured payloads before serialization, including nested JSON strings."""
    if isinstance(value, dict):
        return {key: "[REDACTED]" if _SECRET_KEY.fullmatch(re.sub(r"[^a-z]", "", str(key).lower()))
                else redact_data(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_data(item) for item in value]
    if isinstance(value, str):
        return redact(value)
    return value


def redact(text: str) -> str:
    try:
        value = json.loads(text)
    except (ValueError, TypeError):
        pass
    else:
        if isinstance(value, (dict, list)):
            return json.dumps(redact_data(value), ensure_ascii=False)
    # JSON embedded in prose or fenced code must be cleaned structurally too.
    decoder = json.JSONDecoder()
    pieces, cursor = [], 0
    for match in re.finditer(r"[\[{]", text):
        if match.start() < cursor:
            continue
        try:
            value, end = decoder.raw_decode(text, match.start())
        except ValueError:
            continue
        pieces.extend((text[cursor:match.start()], json.dumps(redact_data(value), ensure_ascii=False)))
        cursor = end
    if pieces:
        text = "".join(pieces) + text[cursor:]
    text = re.sub(r"\b(?:sk-[\w-]{8,}|eyJ[\w-]+\.[\w-]+\.[\w-]+)\b", "[REDACTED]", text)
    text = re.sub(r"(?i)\bBearer\s+[^\s,;\"']+", "Bearer [REDACTED]", text)
    text = re.sub(
        r'''(?i)(["'](?:password|passwd|token|access[_-]?token|refresh[_-]?token|api[_-]?key|secret|client[_-]?secret|private[_-]?key|authorization|cookie)["']\s*:\s*)("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s,;}]+)''',
        lambda match: match[1] + '"[REDACTED]"', text,
    )
    return re.sub(
        r"(?i)\b(password|token|api[_-]?key|secret)\s*[=:]\s*[^\s,;\"']+",
        r"\1=[REDACTED]", text,
    )


def image_url(screenshot: Screenshot) -> str:
    """Validate image size/encoding and re-encode to remove embedded metadata.

    Does not remove secrets visible in image pixels. Only synthetic pages are supported.
    """
    try:
        raw = base64.b64decode(screenshot.base64, validate=True)
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as image:
                expected = "PNG" if screenshot.mime_type == "image/png" else "JPEG"
                if image.format != expected or image.width * image.height > 12_000_000:
                    raise AgentError("invalid_image")
                image.load()
                output = io.BytesIO()
                image.convert("RGB").save(output, format="PNG")
        return "data:image/png;base64," + base64.b64encode(output.getvalue()).decode("ascii")
    except (ValueError, binascii.Error, OSError, UnidentifiedImageError,
            Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
        raise AgentError("invalid_image") from error
