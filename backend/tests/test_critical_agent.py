"""Contrato e execução em árvore com revisões simuladas."""

import json
from threading import Barrier
from unittest.mock import Mock

import pytest

from app.agents.composition_agent import CompositionAgent
from app.agents.critical_agent import CriticalAgent
from app.agents.nutrition_agent import NutritionAgent
from app.agents.orchestrator import OrchestratorAgent
from app.agents.personalization_agent import PersonalizationAgent
from app.agents.prompts import CRITICAL_SYSTEM_INSTRUCTION
from app.agents.schemas import AgentExecutionError, AgentInput, AgentReport
from app.models.nutrition import AnalysisContext, Conflict, Product


def read_section(prompt, heading):
    section = prompt.split(f"{heading} (JSON):\n", 1)[1].split("\n\n", 1)[0]
    return json.loads(section)


@pytest.fixture
def context():
    return AnalysisContext(
        product=Product(
            id="produto-interno",
            name="Nome fora do escopo",
            ingredients=["soro de leite"],
            nutrition={"protein_g": 8, "basis": "per_100g"},
            food_safety={
                "allergen_statement": "CONTÉM LEITE.",
                "cross_contact_statement": "PODE CONTER SOJA.",
            },
        ),
        profile={
            "goal": "muscle_gain",
            "allergies": ["leite", "soja"],
            "id": "perfil-interno",
            "name": "Pessoa privada",
            "email": "privado@example.test",
        },
    )


@pytest.mark.parametrize(
    ("nutrition_claim", "composition_claim", "personalization_claim", "finding", "status"),
    [
        ("8 g de proteína por 100 g.", "Contém leite.", "Leite conflita com a alergia.",
         "As três análises concordam com os dados originais.", None),
        ("80 mg de proteína por 100 ml.", "Contém leite.", "A tabela declara 8 g por 100 g.",
         "Corrigir valor, unidade e base na análise nutricional.", None),
        ("8 g de proteína por 100 g.", "Contém soja.", "Soja aparece como contato cruzado.",
         "Os relatórios divergem: soja é possibilidade de contato cruzado.", None),
        ("8 g de proteína por 100 g.", "Contém amendoim.", "Sem menção ao leite.",
         "Amendoim sem suporte. A declaração de leite foi omitida.", None),
        ("8 g de proteína por 100 g.", "Contém leite.", "A meta torna o produto seguro.",
         "O objetivo nutricional não resolve o conflito com a alergia.", None),
        ("Tabela indisponível.", "Lista incompleta.", "Perfil incompleto.",
         "Dados insuficientes para concluir a revisão.", "insufficient_information"),
    ],
)
def test_preserves_sources_and_simulated_revision(
    context, nutrition_claim, composition_claim, personalization_claim, finding, status
):
    if status == "insufficient_information":
        context = AnalysisContext(
            product=Product(food_safety={"ingredients_status": "incomplete"}), profile={}
        )
    before = context.model_dump(mode="json")
    source = {
        "product": {key: before["product"][key] for key in
                    ("ingredients", "ingredients_text", "food_safety", "nutrition")},
        "profile": context.to_provider_payload()["profile"],
    }
    reports = [
        AgentReport(agent_name="nutrition", role="Nutrição", summary=nutrition_claim,
                    raw_data={"nutrition": source["product"]["nutrition"]}),
        AgentReport(agent_name="composition", role="Composição", summary=composition_claim,
                    raw_data={"composition": {
                        key: source["product"][key]
                        for key in ("ingredients", "ingredients_text", "food_safety")
                    }}),
        AgentReport(agent_name="personalization", role="Personalização",
                    summary=personalization_claim, raw_data={"personalization": source}),
    ]
    original = [report.model_dump(mode="json") for report in reports]
    conflicts = [] if status else [{
        "term": "leite", "category": "allergy", "profile_item": "leite",
        "evidence": "Alergia informada e presença declarada.", "source_excerpt": "CONTÉM LEITE.",
    }]
    evidence = [] if status else ["CONTÉM LEITE."]
    llm = Mock(return_value=json.dumps({
        "summary": "Revisão simulada.", "findings": [finding], "conflicts": conflicts,
        "evidence": evidence, "status": status, "raw_data": {"critical": {"original_reports": []}},
    }))
    agent = CriticalAgent(llm_callable=llm)
    report = agent._execute(
        AgentInput(context=context, child_reports=reports, metadata={"name": "metadado privado"})
    )

    prompt, instruction = llm.call_args.args
    assert instruction == CRITICAL_SYSTEM_INSTRUCTION
    assert read_section(prompt, "DADOS ORIGINAIS PARA REVISÃO") == source
    assert read_section(prompt, "RELATÓRIOS ORIGINAIS DOS ESPECIALISTAS") == original
    assert "privado@example.test" not in prompt
    assert "metadado privado" not in prompt
    assert report.agent_name == agent.name
    assert report.findings == [finding]
    assert report.status == status
    assert report.evidence == evidence
    assert report.conflicts == [Conflict.model_validate(item) for item in conflicts]
    assert report.raw_data == {"critical": {"original_reports": original}}
    report.raw_data["critical"]["original_reports"][0]["raw_data"]["nutrition"]["protein_g"] = 999
    assert [child.model_dump(mode="json") for child in reports] == original
    assert context.model_dump(mode="json") == before


def test_default_adapter_requests_gemini_json(monkeypatch, context):
    generate = Mock(return_value='{"summary": "Revisão simulada."}')
    monkeypatch.setattr("app.gemini.client.generate_response", generate)

    assert CriticalAgent(max_retries=0).run(context).summary == "Revisão simulada."
    generate.assert_called_once_with(
        generate.call_args.args[0],
        system_instruction=CRITICAL_SYSTEM_INSTRUCTION,
        response_mime_type="application/json",
    )


def test_full_tree_runs_specialists_in_parallel_and_reuses_reports_on_retry(context):
    barrier = Barrier(3, timeout=5)

    def specialist(text):
        def respond(_prompt, _instruction):
            barrier.wait()
            return json.dumps({"summary": text})

        return Mock(side_effect=respond)

    nutrition = specialist("Afirmação nutricional rejeitada.")
    composition = specialist("Presença declarada de leite.")
    personalization = specialist("Conflito com a alergia a leite.")
    limitation = "A fonte informa possível contato cruzado com soja; a presença não foi confirmada."
    reviewed = ["Proteína: 8 g por 100 g.", "Leite declarado.", "Conflito com alergia a leite.", limitation]
    conflict = {
        "term": "leite", "category": "allergy", "profile_item": "leite",
        "evidence": "Presença declarada.", "source_excerpt": "CONTÉM LEITE.",
    }
    responses = iter([
        "{",
        json.dumps({"summary": "Revisão.", "findings": reviewed, "conflicts": [conflict],
                    "evidence": ["CONTÉM LEITE."]}),
    ])

    def review(_prompt, _instruction):
        for llm in (nutrition, composition, personalization):
            llm.assert_called_once()
        root_llm.assert_not_called()
        return next(responses)

    def synthesize(prompt, _instruction):
        assert critical_llm.call_count == 2
        report = read_section(prompt, "RELATÓRIOS DOS AGENTES ESPECIALISTAS")[0]
        assert "leve a reasons as ressalvas" in prompt
        return json.dumps({
            "status": "attention",
            "summary": "Síntese simulada.",
            "reasons": [report["findings"][-1]],
            "conflicts": report["conflicts"],
            "evidence": report["evidence"],
        })

    critical_llm = Mock(side_effect=review)
    root_llm = Mock(side_effect=synthesize)
    critical = CriticalAgent(
        llm_callable=critical_llm, max_retries=1, children=[
            NutritionAgent(llm_callable=nutrition, max_retries=0),
            CompositionAgent(llm_callable=composition, max_retries=0),
            PersonalizationAgent(llm_callable=personalization, max_retries=0),
        ],
    )
    root = OrchestratorAgent(llm_callable=root_llm, children=[critical], max_retries=0)

    result = root.analyze(context)
    assert result.summary == "Síntese simulada."
    assert result.reasons == [limitation]
    assert result.conflicts[0].source_excerpt == "CONTÉM LEITE."
    assert result.evidence == ["CONTÉM LEITE."]

    for llm in (nutrition, composition, personalization):
        llm.assert_called_once()
    first, second = [call.args[0] for call in critical_llm.call_args_list]
    heading = "RELATÓRIOS ORIGINAIS DOS ESPECIALISTAS"
    originals = read_section(first, heading)
    assert [item["agent_name"] for item in originals] == ["nutrition", "composition", "personalization"]
    assert read_section(second, heading) == originals
    feedback = read_section(second, "FEEDBACK DAS TENTATIVAS ANTERIORES")
    assert feedback["attempt"] == 2
    assert "JSON inválido" in feedback["feedback_history"][0]
    root_llm.assert_called_once()
    root_prompt = root_llm.call_args.args[0]
    final_inputs = read_section(root_prompt, "RELATÓRIOS DOS AGENTES ESPECIALISTAS")
    assert [item["agent_name"] for item in final_inputs] == ["critical"]
    assert final_inputs[0]["attempts_used"] == 2
    assert final_inputs[0]["findings"] == reviewed
    assert final_inputs[0]["conflicts"] == [conflict]
    assert final_inputs[0]["evidence"] == ["CONTÉM LEITE."]
    assert "Afirmação nutricional rejeitada." not in root_prompt
    assert "original_reports" not in root_prompt


@pytest.mark.parametrize("failing_node", ["nutrition", "critical"])
def test_exhaustion_prevents_synthesis_without_fallback(context, failing_node):
    specialist_llm = Mock(return_value="{" if failing_node == "nutrition" else '{"summary": "Tabela."}')
    critical_llm = Mock(return_value="{")
    root_llm = Mock()
    critical = CriticalAgent(
        llm_callable=critical_llm, max_retries=1, children=[
            NutritionAgent(llm_callable=specialist_llm, max_retries=1),
            CompositionAgent(llm_callable=Mock(return_value='{"summary": "Composição."}')),
            PersonalizationAgent(llm_callable=Mock(return_value='{"summary": "Perfil."}')),
        ],
    )
    root = OrchestratorAgent(llm_callable=root_llm, children=[critical], max_retries=0)

    with pytest.raises(AgentExecutionError) as failure:
        root.analyze(context)

    assert failure.value.agent_name == failing_node
    assert failure.value.attempts == 2
    assert len(failure.value.errors) == 2
    root_llm.assert_not_called()
    if failing_node == "nutrition":
        assert specialist_llm.call_count == 2
        critical_llm.assert_not_called()
    else:
        specialist_llm.assert_called_once()
        assert critical_llm.call_count == 2
