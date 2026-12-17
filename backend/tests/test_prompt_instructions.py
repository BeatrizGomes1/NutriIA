"""Regressões offline do texto das instruções e do versionamento do cache."""

from uuid import uuid4

import pytest

from app.agents.prompts import (
    COMPOSITION_SYSTEM_INSTRUCTION,
    CRITICAL_SYSTEM_INSTRUCTION,
    NUTRITION_SYSTEM_INSTRUCTION,
    ORCHESTRATOR_SYSTEM_INSTRUCTION,
    PERSONALIZATION_SYSTEM_INSTRUCTION,
)
from app.config.settings import Settings
from app.models.nutrition import Product
from app.models.user import UserProfile
from app.services.nutrition_workflow_service import build_analysis_cache_key


@pytest.mark.parametrize(
    ("instruction", "clauses"),
    [
        pytest.param(
            NUTRITION_SYSTEM_INSTRUCTION,
            ('sem chamar essa referência de porção', 'represente null como "não informado"',
             'Zero é um valor declarado', '"significativo" sem referência adequada'),
            id="nutrition",
        ),
        pytest.param(
            COMPOSITION_SYSTEM_INSTRUCTION,
            ('não confirma um alergênico no produto', 'possível contato cruzado',
             'copie as declarações literalmente'),
            id="composition",
        ),
        pytest.param(
            PERSONALIZATION_SYSTEM_INSTRUCTION,
            ('não comprova a presença efetiva', 'corrompido, incompleto ou ambíguo',
             'não minimize riscos de alergia', 'health_conditions', 'health_condition'),
            id="personalization",
        ),
        pytest.param(
            CRITICAL_SYSTEM_INSTRUCTION,
            ('Conteste explicitamente afirmações sem sustentação', 'nomeie o agente de origem',
             'a confiança na evidência, a confiança na interpretação',
             'como "oficial" sem fonte', 'health_conditions', 'health_condition'),
            id="critical",
        ),
        pytest.param(
            ORCHESTRATOR_SYSTEM_INSTRUCTION,
            ('copie trechos literais dos dados originais', 'Preserve em `reasons` as ressalvas',
             '"PODE CONTER" confirma a existência de um aviso', 'health_conditions', 'health_condition'),
            id="orchestrator",
        ),
    ],
)
def test_v0020_prompt_includes_semantic_instructions(instruction, clauses):
    normalized = " ".join(instruction.split())
    for clause in clauses:
        assert clause in normalized


def test_v0022_default_preserves_cache_separation(monkeypatch):
    monkeypatch.delenv("ANALYSIS_PROMPT_VERSION", raising=False)
    settings = Settings(_env_file=None)
    assert settings.analysis_prompt_version == "v0022"
    user_id, product, profile = uuid4(), Product(), UserProfile()
    common = {"provider": "gemini", "model": settings.gemini_model}

    old = build_analysis_cache_key(user_id, product, profile, prompt_version="v0020", **common)
    new = build_analysis_cache_key(
        user_id, product, profile, prompt_version=settings.analysis_prompt_version, **common
    )

    assert old != new
