"""Synthetic instruction catalog, searched through an MCP tool, not routing keywords."""
import math
import re
from collections import Counter

INSTRUCTION = {
    "id": "demo-access-v1",
    "title": "Тестовый сценарий запроса доступа / access permission denied",
    "synthetic": True,
    "text": (
        "Откройте форму «Запросить доступ». В демосервисе ресурс repo-alpha, роль reader. "
        "Это синтетические значения, а не регламент компании. Укажите обоснование и проверьте данные. "
        "Отправьте запрос самостоятельно. Сервис вернёт request_id. Проверка через "
        "get_access_request_status подтверждает создание запроса, но не выдачу доступа. "
        "Если роль неизвестна, уточните её у наставника."
    ),
}
CATALOG = [INSTRUCTION, {
    "id": "demo-onboarding-v1", "title": "Знакомство с командой и наставником",
    "synthetic": True,
    "text": "Тестовая инструкция: обсудите цель первой задачи с наставником команды. "
            "Если инструкция недоступна, обратитесь к наставнику. Это синтетический пример.",
}]


def _terms(text):
    # Language-neutral index with prefix normalization for Russian inflections.
    return Counter(word[:6] for word in re.findall(r"[^\W_]+", text.casefold()) if len(word) > 2)


def search_instructions(query: str) -> list[dict]:
    """Rank catalog documents by term relevance; query is chosen by the agent."""
    if len(query) > 12_000:
        raise ValueError("Query too long")
    terms = _terms(query)
    ranked = []
    for doc in CATALOG:
        indexed = _terms(doc["title"] + " " + doc["text"])
        score = sum(1 + math.log(indexed[word]) for word in terms if indexed[word])
        if score:
            ranked.append((score, doc))
    return [dict(doc) for _, doc in sorted(ranked, key=lambda item: -item[0])[:5]]


def read_instruction(instruction_id: str) -> dict:
    """Read a complete instruction by its catalog ID."""
    for doc in CATALOG:
        if doc["id"] == instruction_id:
            return dict(doc)
    raise ValueError("Unknown instruction")
