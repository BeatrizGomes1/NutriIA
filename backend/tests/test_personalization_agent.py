"""Testes de contrato e execução usando avaliações simuladas."""

import json
from unittest.mock import Mock

import pytest

from app.agents.base import BaseAgent
from app.agents.composition_agent import CompositionAgent
from app.agents.nutrition_agent import NutritionAgent
from app.agents.orchestrator import OrchestratorAgent
from app.agents.personalization_agent import PersonalizationAgent
from app.agents.prompts import PERSONALIZATION_SYSTEM_INSTRUCTION
from app.agents.schemas import AgentExecutionError, AgentReport
from app.models.nutrition import AnalysisContext, Conflict, Product


@pytest.mark.parametrize(
    ("profile", "product", "finding", "conflict", "status"),
    [
        ({"goal": "muscle_gain"}, {"nutrition": {"protein_g": 12, "basis": "per_100g"}},
         "Proteína declarada: 12 g por 100 g.", None, None),
        ({"allergies": ["leite"]}, {"food_safety": {"allergen_statement": "CONTÉM LEITE."}},
         "Presença declarada de leite.", ("allergy", "leite", "CONTÉM LEITE."), None),
        ({"allergies": ["soja"]}, {"food_safety": {"cross_contact_statement": "PODE CONTER SOJA."}},
         "Possível contato cruzado com soja.", ("allergy", "soja", "PODE CONTER SOJA."), None),
        ({"restrictions": ["leite", "trigo"]}, {"ingredients": ["soro de leite", "farinha de trigo"]},
         "Soro de leite e farinha de trigo são pertinentes às duas restrições.",
         ("restriction", "leite", "soro de leite"), None),
        ({"preferences": ["sem açúcar"]}, {"ingredients": ["açúcar"]},
         "Açúcar diverge da preferência.", ("preference", "sem açúcar", "açúcar"), None),
        ({"goal": "muscle_gain", "allergies": ["leite"]},
         {"nutrition": {"protein_g": 12}, "ingredients": ["caseína"]},
         "A proteína declarada não resolve a possível incompatibilidade com leite.",
         ("allergy", "leite", "caseína"), None),
        ({}, {"ingredients": ["aveia"]}, "Perfil indisponível.", None, "insufficient_information"),
        ({"allergies": ["leite"]}, {}, "Composição indisponível.", None, "insufficient_information"),
    ],
)
def test_preserves_authorized_input_and_simulated_findings(profile, product, finding, conflict, status):
    context = AnalysisContext(
        product=Product(id="produto-interno", name="Texto fora do escopo", **product),
        profile={**profile, "id": "perfil-interno", "name": "Nome Privado",
                 "email": "privado@example.test", "age_range": "idade privada",
                 "campo_privado_extra": ["campo futuro fora do contrato"]},
    )
    before = context.model_dump(mode="json")
    conflicts = []
    if conflict:
        category, profile_item, excerpt = conflict
        conflicts.append(dict(
            category=category, profile_item=profile_item, term=excerpt,
            evidence=finding, source_excerpt=excerpt,
        ))
    evidence = [conflict[2]] if conflict else []
    llm = Mock(return_value=json.dumps({
        "summary": "Relatório simulado.",
        "status": status,
        "findings": [finding],
        "conflicts": conflicts,
        "evidence": evidence,
        "raw_data": {"personalization": {"profile": {"name": "valor gerado"}}},
        "agent_name": "identidade gerada",
        "attempts_used": 9,
    }))
    agent = PersonalizationAgent(llm_callable=llm, max_retries=0)
    report = agent.run(context, metadata={"private": "metadado privado"})

    assert isinstance(agent, BaseAgent)
    assert isinstance(report, AgentReport)
    prompt, instruction = llm.call_args.args
    assert instruction == PERSONALIZATION_SYSTEM_INSTRUCTION
    source = {
        "product": {key: before["product"][key] for key in
                    ("ingredients", "ingredients_text", "food_safety", "nutrition")},
        "profile": {key: profile.get(key) for key in
                    ("goal", "allergies", "restrictions", "preferences", "health_conditions")},
    }
    assert json.loads(prompt.split("\n", 1)[1]) == source
    assert report.raw_data == {"personalization": source}
    assert report.agent_name == agent.name
    assert report.attempts_used == 1
    assert report.status == status
    assert report.findings == [finding]
    assert report.evidence == evidence
    assert report.conflicts == [Conflict.model_validate(item) for item in conflicts]
    assert context.model_dump(mode="json") == before
    if profile.get("allergies"):
        report.raw_data["personalization"]["profile"]["allergies"].clear()
        assert context.profile["allergies"] == before["profile"]["allergies"]


def test_default_adapter_requests_gemini_json(monkeypatch):
    generate = Mock(return_value='{"summary": "Simulado."}')
    monkeypatch.setattr("app.gemini.client.generate_response", generate)

    report = PersonalizationAgent(max_retries=0).run(AnalysisContext(product=Product(), profile={}))

    assert report.summary == "Simulado."
    generate.assert_called_once_with(
        generate.call_args.args[0],
        system_instruction=PERSONALIZATION_SYSTEM_INSTRUCTION,
        response_mime_type="application/json",
    )


def test_invalid_responses_retry_without_echoing_invalid_field_values():
    llm = Mock(side_effect=[
        "{", '{"summary": "Simulado.", "evidence": "texto indevido"}', '{"summary": "Corrigido."}',
    ])
    agent = PersonalizationAgent(llm_callable=llm, max_retries=2)
    report = agent.run(AnalysisContext(product=Product(), profile={}))

    assert report.attempts_used == 3
    first_prompt = llm.call_args_list[0].args[0]
    data, retry = llm.call_args_list[2].args[0].split("\n\n", 1)
    assert data == first_prompt
    feedback = json.loads(retry.split("\n", 1)[1])
    assert feedback["attempt"] == 3
    assert "JSON inválido" in feedback["feedback_history"][0]
    assert "evidence" in feedback["feedback_history"][1]
    assert "texto indevido" not in retry


@pytest.mark.parametrize("response", ["{", "[]", "{}", '{"summary": "Simulado.", "conflicts": [{}]}'])
def test_invalid_report_exhausts_attempts(response):
    llm = Mock(return_value=response)
    agent = PersonalizationAgent(llm_callable=llm, max_retries=1)

    with pytest.raises(AgentExecutionError) as failure:
        agent.run(AnalysisContext(product=Product(), profile={}))

    assert failure.value.agent_name == agent.name
    assert failure.value.attempts == llm.call_count == 2
    assert len(failure.value.errors) == 2


def test_orchestrator_receives_reports_from_three_sibling_specialists():
    nutrition_llm = Mock(return_value='{"summary": "Tabela simulada."}')
    composition_llm = Mock(return_value='{"summary": "Composição simulada."}')
    personalization_llm = Mock(return_value='{"summary": "Compatibilidade simulada."}')
    root_llm = Mock(
        return_value='{"status": "insufficient_information", "summary": "Síntese simulada."}'
    )
    agents = [
        NutritionAgent(llm_callable=nutrition_llm, max_retries=0),
        CompositionAgent(llm_callable=composition_llm, max_retries=0),
        PersonalizationAgent(llm_callable=personalization_llm, max_retries=0),
    ]
    root = OrchestratorAgent(llm_callable=root_llm, children=agents, max_retries=0)
    context = AnalysisContext(product=Product(ingredients=["aveia"]), profile={"goal": "muscle_gain"})

    assert root.analyze(context).summary == "Síntese simulada."
    for llm in (nutrition_llm, composition_llm, personalization_llm):
        llm.assert_called_once()
    prompt = root_llm.call_args.args[0]
    section = prompt.split("RELATÓRIOS DOS AGENTES ESPECIALISTAS (JSON):\n", 1)[1]
    reports = json.loads(section.split("\n\n", 1)[0])
    assert [report["agent_name"] for report in reports] == [agent.name for agent in agents]
    assert reports[2]["raw_data"]["personalization"]["profile"]["goal"] == "muscle_gain"
