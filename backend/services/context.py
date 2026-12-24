"""Application context: wires every subsystem together (also used to build isolated contexts for experiments)."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace
from pathlib import Path

from backend.agent.agent import Agent
from backend.agent.foundation import FoundationModel, OllamaFoundationModel, RulesFoundationModel
from backend.config import Settings, ValidationConfig
from backend.database.session import Database
from backend.edge.pipeline import EdgePipeline, load_pipeline
from backend.evaluation.tasks import Task, build_task_pool
from backend.feedback.analyzer import FeedbackAnalyzer
from backend.feedback.offline import OfflineDemoLLM
from backend.feedback.ollama_client import LLMClient, OllamaClient
from backend.knowledge.classes import ClassManager
from backend.knowledge.embeddings import EmbeddingBackend, create_embedder
from backend.memory.manager import MemoryManager
from backend.memory.policy import PolicyManager
from backend.services.events import EventHub
from backend.validation.engine import ValidationEngine

log = logging.getLogger("promeus")


@dataclass
class AppContext:
    settings: Settings
    db: Database
    embedder: EmbeddingBackend
    llm: LLMClient
    analyzer: FeedbackAnalyzer
    foundation: FoundationModel
    edge: EdgePipeline
    memory: MemoryManager
    policies: PolicyManager
    classes: ClassManager
    validation: ValidationEngine
    agent: Agent
    hub: EventHub
    vcfg: ValidationConfig
    tasks: list[Task]
    sim: object | None = None
    extras: dict = field(default_factory=dict)

    def derive(self, db: Database | None = None, llm: LLMClient | None = None, vcfg: ValidationConfig | None = None, hub: EventHub | None = None,
               tasks: list[Task] | None = None) -> "AppContext":
        """Isolated copy (own DB / LLM / validation config) sharing the frozen edge model and embedder."""
        llm = llm or self.llm
        memory = MemoryManager(self.embedder)
        policies = PolicyManager()
        return replace(self, db=db or self.db, llm=llm, analyzer=FeedbackAnalyzer(llm), memory=memory, policies=policies,
                       validation=ValidationEngine(memory), agent=Agent(self.foundation, memory, policies),
                       hub=hub or self.hub, vcfg=vcfg or self.vcfg, tasks=tasks or self.tasks, sim=None, extras={})


def make_llm(settings: Settings) -> LLMClient:
    if settings.feedback_backend == "offline_demo":
        return OfflineDemoLLM()
    return OllamaClient(settings.ollama_base_url, settings.feedback_model, settings.ollama_timeout_s, settings.ollama_retries)


def build_context(settings: Settings, db: Database | None = None, llm: LLMClient | None = None, hub: EventHub | None = None,
                  embedder: EmbeddingBackend | None = None) -> AppContext:
    db = db or Database(settings.database_url)
    embedder = embedder or create_embedder(settings.embedding_backend, settings.embedding_model)
    llm = llm or make_llm(settings)
    edge = load_pipeline(Path(settings.edge_model_path))
    if settings.foundation_backend == "ollama":
        foundation: FoundationModel = OllamaFoundationModel(settings.foundation_artifact_path, OllamaClient(
            settings.ollama_base_url, settings.foundation_model, settings.ollama_timeout_s, 0))
    else:
        foundation = RulesFoundationModel(settings.foundation_artifact_path)
    memory, policies = MemoryManager(embedder), PolicyManager()
    log.info("embedding backend: %s | feedback backend: %s (%s) | foundation: %s", embedder.name, llm.backend, llm.model, foundation.model_name)
    return AppContext(
        settings=settings, db=db, embedder=embedder, llm=llm, analyzer=FeedbackAnalyzer(llm), foundation=foundation, edge=edge,
        memory=memory, policies=policies,
        classes=ClassManager(embedder, settings.class_match_threshold, settings.class_duplicate_threshold),
        validation=ValidationEngine(memory), agent=Agent(foundation, memory, policies), hub=hub or EventHub(),
        vcfg=settings.validation, tasks=build_task_pool(edge))
