# Контракты интеграции

## Расширение → FastAPI

Перед сбором снимка content script отправляет внутреннее сообщение AABY_PREPARE в background. Оно готовит сессию/профиль и дожидается обновления страницы через AABY_SESSION. После следующего кадра собирается DOM и отправляется AABY_RUN. Повторное уведомление профиля во время run не выполняется. Это защищает snapshot_id от устаревания из-за собственных обновлений шапки/профиля.

`GET /v1/me` возвращает `{user_id, profile}` для проверенного токена. Профиль синтетический: имя, команда, роль, первая неделя/задача, цель и контакт наставника. Клиент не задаёт профиль тела run. Состояние task дополняется `stage` (clarify/prepare/verify/done) и `next_step`; это поля отображения, завершение по-прежнему определяется проверенным сервисом. SSE task.updated передаёт их в расширение. AABY_SESSION автоматически связывает демоформу с диалогом; session_id скрыт от пользовательского пути.

Все `/v1/...` требуют `Authorization: Bearer <user_token>`. Локальные тестовые аккаунты описаны в README. Без токена — 401 с WWW-Authenticate: Bearer; чужая или старая сессия без владельца — 404. Поле owner_id клиента не определяет владельца: сервер берёт его из проверенного токена. SSE требует тот же Authorization, что и создание run. Авторизация действует до чтения сессии и её событий.

Список доступных инструкций формируется сервером и передаётся runtime отдельным контекстом. Результаты MCP-поиска фильтруются до журналирования и модели; запрещённый read_instruction не вызывает MCP и завершает run с knowledge_forbidden. Researcher наследует ограничения. Демосервис требует пользовательский Bearer при POST /requests и проверяет владельца session_id и право операции. Служебный AABY_DEMO_TOKEN используется только серверным MCP для чтения результата и не заменяет пользовательский токен.

- `POST /v1/sessions` → `201 {"id":"uuid"}`.
- `GET /v1/sessions/{sid}` → `{id,status,hints,messages,task}`.
- `POST /v1/sessions/{sid}/runs` → `202 {id,snapshot_id,state,error,response}`.
- `GET /v1/sessions/{sid}/runs/{rid}` → тот же объект, `state`: pending / succeeded / failed.
- `GET /v1/sessions/{sid}/runs/{rid}/events` → `text/event-stream`.
- `POST /v1/sessions/{sid}/turns` → старая синхронная demo-подсказка без оркестрации. Для полного сценария использовать runs.

Тело run:

```json
{
  "request_id": "unique-idempotency-key",
  "message": "Не могу открыть репозиторий",
  "service_request_id": null,
  "page": {
    "snapshot_id": "unique-per-capture",
    "url": "http://127.0.0.1:8001/",
    "title": "Доступы",
    "elements": [{"id":"e12","role":"button","label":"Запросить доступ","disabled":false}]
  }
}
```

`page.screenshot` необязателен: `{mime_type:"image/png"|"image/jpeg",base64:"..."}`. Ограничения: весь запрос 8 МБ, изображение 12 млн пикселей, до 300 элементов. Роли: button / link / textbox / combobox / other. ID элементов уникальны в снимке. Изображение проверяется и перекодируется до обращения к модели. Сырые изображения и DOM не сохраняются.

После пользовательской отправки формы расширение передаёт `service_request_id` из ответа сервиса; для локальной демостраницы он находится в `document.body.dataset.aabyRequestId`. Текст «готово» без ID не устанавливает факт создания заявки.

Hint:

```json
{
  "snapshot_id":"unique-per-capture",
  "text":"Нажми «Запросить доступ», чтобы открыть форму.",
  "status":"waiting_user",
  "highlight_element_id":"e12",
  "source_ids":["demo-access-v1"],
  "mode":"demo"
}
```

Статусы: needs_context / waiting_user / waiting_service / completed. Модель возвращает только первые три; completed устанавливается сервером после проверки сервиса. Submitted/pending подтверждают создание заявки, а не выдачу доступа. Approved подтверждает доступ; rejected возвращает needs_context.

Расширение применяет подсветку только при совпадении snapshot_id, существовании доступного элемента в текущем реестре и актуальном DOM. Навигация/изменение DOM инвалидирует снимок и снимает подсветку. Координаты и команды выполнения модель не возвращает.

## История и задача

`messages` — полный очищенный диалог в порядке seq: `{seq,role,text,snapshot_id,run_id,created_at,run_state,error}`. Для синхронных/старых сообщений run_id/run_state/error могут быть null. Время формируется БД, порядок определяется seq. Клиенту не нужно повторно передавать историю.

`task` изначально null, после начала оркестрации содержит `{goal,plan,status,checkpoints,service_result}`. Checkpoint: `{kind,evidence,snapshot_id}`. Сохраняются последние 100 checkpoints в текущем состоянии; полный журнал остаётся в событиях. Ошибка переводит задачу в failed с error, новый ход снимает старую ошибку. План модели не устанавливает успешность действий.

Повтор request_id с прежним телом возвращает тот же run. Изменённое тело → 409 idempotency_conflict; новый ход при pending → 409 session_busy. При создании run вопрос сохраняется атомарно; Hint, assistant-сообщение и итоговые события также сохраняются одной транзакцией. После перезапуска pending → failed/run_interrupted.

## SSE

```text
id: 17
event: tool.finished
data: {"name":"search_instructions","result":[]}

id: 18
event: hint
data: {"snapshot_id":"s1","text":"Уточни ресурс","status":"needs_context","highlight_element_id":null,"source_ids":[],"mode":"demo"}
```

Типы: run.started, task.updated, tool.started, tool.finished, tool.failed, research.started, research.finished, hint, run.succeeded, run.failed. ID монотонны в БД и могут иметь пропуски. `Last-Event-ID`/`?after=N` возвращает только события с большим ID. Завершающее событие закрывает поток. Повторный запрос не запускает агента. Поток сообщает прогресс и проверенные результаты; сырые токены/непроверенный JSON модели не транслируются. Клиент игнорирует дубли и старые снимки.

## MCP и исследователь

Knowledge MCP (stdio): `search_instructions(query)` и `read_instruction(instruction_id)`. Поиск идёт по каталогу синтетических документов, выбор запроса делает модель с учётом диалога.

Demo-service MCP (отдельный stdio-процесс): `get_access_request_status(request_id,session_id)`. Агентский инструмент не принимает эти аргументы от модели: runtime подставляет их из текущего принятого run. Адрес сервиса и токен задаёт окружение сервера; модель не может выбрать URL.

Researcher получает вопрос, выполняет MCP-поиск и чтение до трёх инструкций, затем отдельный вызов модели со схемой `{summary,source_ids}`. Источники проверяются по фактически прочитанным документам. Инструмент не создаёт дочерних исследователей и не выполняет записи.

Runtime держит MCP-контексты в одной worker-задаче, использует очередь до восьми ожидающих работ и один последовательный обработчик. Основной модельный цикл — до шести итераций / двенадцати вызовов инструментов, общий таймаут 90 секунд. Несколько процессов API не поддерживаются.

## Синтетический HTTP-сервис

- `POST /requests` с `{session_id,resource:"repo-alpha",role:"reader"}` → 201 `{request_id,session_id,resource,role,status:"submitted"}`. Вызывается пользователем через форму, не агентом.
- `GET /requests/{rid}?session_id={sid}` с `Authorization: Bearer $AABY_DEMO_TOKEN` → те же поля. Несовпадающая сессия/неизвестный ID → 404, неверный токен → 401.

Для корпоративного сервиса нужно отдельно согласовать авторизацию, принадлежность заявки проверенной учётной записи, ресурсы/роли и получение ID расширением. session_id локального демо не заменяет аутентификацию пользователя.

## Ошибки и данные

HTTP: 400 invalid_json/invalid_event_id, 404 session_not_found/run_not_found, 409 session_busy/idempotency_conflict/async_runs_required, 413 payload_too_large, 422 invalid_turn.

Run errors: invalid_image, queue_full, runtime_unavailable, knowledge_unavailable/knowledge_invalid_response, service_context_required/service_unavailable/service_invalid_response, researcher_unavailable/research_invalid_response, model_timeout/model_unavailable/model_invalid_response/model_incomplete_response/model_invalid_target/model_invalid_sources/model_invalid_tool, agent_step_limit/agent_timeout/agent_failed, run_interrupted. Тексты внешних исключений не выдаются клиенту.

Значения секретных JSON-полей удаляются рекурсивно до сериализации контекста, задачи, журнала и сообщений. Обрабатываются вложенные объекты/массивы и JSON в строках; текстовые Bearer, ключи и присваивания маскируются дополнительно. Пиксели изображений не редактируются. Авторизация пока использует синтетические учётные записи и токены, поэтому стенд ограничен локальными синтетическими данными.
