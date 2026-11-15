"""Synthetic intern context; no real employee information."""
PROFILES = {
    "demo-alice": {
        "name": "Алиса", "team": "Команда поиска · учебный стенд", "role": "Backend-стажёр",
        "week": 1, "goal": "Получить reader-доступ к repo-alpha для первой задачи",
        "first_task": "Изучить README репозитория перед обсуждением первого изменения",
        "mentor": "Михаил · тестовый наставник", "mentor_contact": "Учебный канал #buddy-help",
        "milestones": ["Познакомиться с командой", "Получить доступ к материалам", "Обсудить первую задачу"],
        "synthetic": True,
    },
    "demo-bob": {
        "name": "Борис", "team": "Команда аналитики · учебный стенд", "role": "Стажёр-аналитик",
        "week": 1, "goal": "Познакомиться с процессами команды и уточнить первую задачу",
        "first_task": "Обсудить учебную задачу с наставником; backend-доступ не согласован",
        "mentor": "Анна · тестовый наставник", "mentor_contact": "Учебный канал #buddy-help",
        "milestones": ["Познакомиться с командой", "Уточнить инструменты", "Обсудить первую задачу"],
        "synthetic": True,
    },
}


def profile_for(user_id):
    return dict(PROFILES[user_id])
