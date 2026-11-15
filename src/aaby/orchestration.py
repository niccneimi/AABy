"""Per-run task state and read-only tool dispatcher shared by both agent modes."""
import copy
import json

from aaby.contracts import Hint, TaskPlan
from aaby.errors import AgentError
from aaby.privacy import redact_data


def tool(name, description, properties, required):
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required,
                           "additionalProperties": False}}}


TOOLS = [
    tool("search_instructions", "Search the instruction catalog. Use current intent and conversation context.",
         {"query": {"type": "string", "maxLength": 12000}}, ["query"]),
    tool("read_instruction", "Read a complete instruction by a known source ID.",
         {"instruction_id": {"type": "string", "maxLength": 100}}, ["instruction_id"]),
    tool("research_instructions", "Delegate a difficult instruction question to a grounded researcher.",
         {"query": {"type": "string", "maxLength": 4000}}, ["query"]),
    tool("update_task", "Update the user's goal and the plan. Does not establish completion.",
         TaskPlan.model_json_schema()["properties"], ["goal", "plan"]),
    tool("get_access_request_status", "Verify the request ID supplied by the user, bound to this session.", {}, []),
]


class TaskContext:
    def __init__(self, turn, history, knowledge, service=None, session_id="", task=None, on_event=None,
                 allowed_instruction_ids=None, profile=None):
        self.turn, self.knowledge, self.service, self.session_id = turn, knowledge, service, session_id
        self.on_event = on_event or (lambda kind, data: None)
        self.allowed_instruction_ids = allowed_instruction_ids
        self.profile = profile or {}
        initial = next((m["text"] for m in history if m["role"] == "user"), turn.message)
        self.state = copy.deepcopy(task) if task else {
            "goal": initial, "plan": ["Найти инструкцию", "Помочь заполнить форму", "Проверить создание запроса"],
            "checkpoints": [], "status": "in_progress", "service_result": None,
            "stage": "clarify", "next_step": "Уточни, к какому ресурсу нужен доступ",
        }
        self.state["status"] = "in_progress"
        self.state.pop("error", None)
        self.documents = {}
        self.emit("task.updated", self.state)

    def emit(self, kind, data):
        self.on_event(kind, redact_data(copy.deepcopy(data)))

    def checkpoint(self, kind, evidence):
        self.state["checkpoints"].append({"kind": kind, "evidence": redact_data(evidence),
                                           "snapshot_id": self.turn.page.snapshot_id})
        self.state["checkpoints"] = self.state["checkpoints"][-100:]
        self.emit("task.updated", self.state)

    async def execute(self, name, args, researcher=None):
        definitions = {t["function"]["name"]: t["function"]["parameters"] for t in TOOLS}
        schema = definitions.get(name)
        if schema is None or not isinstance(args, dict) or set(args) != set(schema["required"]):
            raise AgentError("model_invalid_tool")
        for key, value in args.items():
            prop = schema["properties"][key]
            if prop["type"] == "string" and (not isinstance(value, str) or not value.strip()
                                               or len(value) > prop.get("maxLength", 4000)):
                raise AgentError("model_invalid_tool")
        args = redact_data(args)
        self.emit("tool.started", {"name": name, "arguments": args})
        try:
            if name == "search_instructions":
                result = await self.knowledge.search(args["query"])
                if self.allowed_instruction_ids is not None:
                    result = [doc for doc in result if doc["id"] in self.allowed_instruction_ids]
                self.documents.update({doc["id"]: redact_data(doc) for doc in result})
                if result:
                    self.state["stage"] = "prepare"
                self.checkpoint("instructions_found", {"source_ids": [doc["id"] for doc in result]})
            elif name == "read_instruction":
                if (self.allowed_instruction_ids is not None
                        and args["instruction_id"] not in self.allowed_instruction_ids):
                    raise AgentError("knowledge_forbidden")
                result = await self.knowledge.read(args["instruction_id"])
                if result["id"] != args["instruction_id"]:
                    raise AgentError("knowledge_invalid_response")
                self.documents[result["id"]] = redact_data(result)
                self.checkpoint("instruction_read", {"source_id": result["id"]})
            elif name == "research_instructions":
                if researcher is None:
                    raise AgentError("researcher_unavailable")
                result = await researcher(args["query"], self)
                self.checkpoint("research_finished", {"source_ids": result["source_ids"]})
            elif name == "update_task":
                plan = TaskPlan.model_validate(args)
                if any(len(step) > 1000 for step in plan.plan):
                    raise AgentError("model_invalid_tool")
                self.state.update(plan.model_dump())
                self.state["status"] = "in_progress"
                self.emit("task.updated", self.state)
                result = {"goal": plan.goal, "plan": plan.plan}
            else:
                rid = self.turn.service_request_id
                if not rid or not self.service or not self.session_id:
                    raise AgentError("service_context_required")
                result = await self.service.status(rid, self.session_id)
                if result["request_id"] != rid or result["session_id"] != self.session_id:
                    raise AgentError("service_invalid_response")
                self.state["service_result"] = result
                self.state["stage"] = "verify"
                self.checkpoint("service_verified", result)
        except AgentError as error:
            self.emit("tool.failed", {"name": name, "error": error.code})
            raise
        self.emit("tool.finished", {"name": name, "result": result})
        return redact_data(result)

    async def verified_hint(self, mode):
        if not self.turn.service_request_id:
            return None
        result = await self.execute("get_access_request_status", {})
        if result["status"] == "rejected":
            self.state["status"] = "needs_context"
            hint = Hint(snapshot_id=self.turn.page.snapshot_id, status="needs_context", mode=mode,
                        text="Запрос отклонён. Уточни причину у наставника; доступ не выдан.")
        else:
            self.state["status"] = "completed"
            text = ("Доступ подтверждён сервисом." if result["status"] == "approved" else
                    "Создание запроса подтверждено сервисом. Доступ пока не выдан.")
            hint = Hint(snapshot_id=self.turn.page.snapshot_id, status="completed", mode=mode,
                        text=f"{text} Ресурс: {result['resource']}, роль: {result['role']}. ID: {result['request_id']}.")
        self.state["stage"] = "done" if hint.status == "completed" else "prepare"
        self.state["next_step"] = ("Ожидай согласования; затем проверь доступ к repo-alpha"
                                   if result["status"] in ("submitted", "pending") else hint.text)
        self.emit("task.updated", self.state)
        return hint

    def final(self, hint):
        self.state["status"] = hint.status
        self.state["next_step"] = hint.text
        self.checkpoint("guidance", {"status": hint.status, "source_ids": hint.source_ids})
        return hint


class DemoWorkflow:
    def __init__(self, knowledge, service):
        self.knowledge, self.service = knowledge, service

    async def respond(self, turn, history, **context):
        from aaby.agent import DemoAgent
        task = TaskContext(turn, history, self.knowledge, self.service, **context)
        confirmed = await task.verified_hint("demo")
        if confirmed:
            return confirmed
        # Demo is deterministic. Live mode lets the model select this tool and its query.
        query = " ".join([turn.message] + [m["text"] for m in history if m["role"] == "user"][-3:])[:12000]
        documents = await task.execute("search_instructions", {"query": query})
        hint = DemoAgent().respond(turn)
        if not documents or not set(hint.source_ids) <= set(task.documents):
            hint = hint.model_copy(update={"source_ids": [], "highlight_element_id": None,
                                           "status": "needs_context", "text": "Уточни, какая инструкция или доступ нужны."})
        return task.final(hint)
