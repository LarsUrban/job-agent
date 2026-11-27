from smolagents import CodeAgent, LiteLLMRouterModel, VisitWebpageTool

from agent_tools import (
    check_known_job,
    get_greenhouse_posting_date,
    save_job,
    search_recent_jobs,
)

model_list = [
    {"model_name": "flash", "litellm_params": {"model": "gemini/gemini-3.8-flash"}},
    {
        "model_name": "flash-lite",
        "litellm_params": {"model": "gemini/gemini-3.5-flash-lite"},
    },
    {
        "model_name": "flash-lite-old",
        "litellm_params": {"model": "gemini/gemini-3.1-flash-lite"},
    },
]

model = LiteLLMRouterModel(
    model_id="flash",
    model_list=model_list,
    client_kwargs={
        "fallbacks": [{"flash": ["flash-lite", "flash-lite-old"]}],
        "num_retries": 2,
    },
)

agent = CodeAgent(
    tools=[
        search_recent_jobs,
        VisitWebpageTool(max_output_length=8000),
        check_known_job,
        get_greenhouse_posting_date,
        save_job,
    ],
    model=model,
    max_steps=8,
)

answer = agent.run(
    "Finde aktuelle Stellenanzeigen für Computational Chemists "
    "oder Simulation Scientists in Deutschland, Österreich oder der Schweiz, vor Ort oder remote. "
    "Nutze search_recent_jobs mit mindestens zwei unterschiedlich formulierten Suchanfragen. "
    "Ignoriere Treffer, deren Arbeitsort außerhalb dieser drei Länder liegt. "
    "Gehe für jede passende Stelle so vor. "
    "1. Prüfe sie mit check_known_job und überspringe bekannte Stellen. "
    "2. Bestimme das Veröffentlichungsdatum. Steht in den Suchergebnissen ein Datum, nimm dieses. "
    "Bei Greenhouse-Links nutze get_greenhouse_posting_date. Erfinde niemals ein Datum. "
    "3. Bestimme Arbeitsort und Gehalt, soweit sie in der Anzeige stehen. Erfinde niemals ein Gehalt. "
    "4. Rufe save_job mit allen gefundenen Angaben auf. "
    "Gib am Ende nur die Stellen zurück, bei denen save_job mit 'ACCEPTED' geantwortet hat, "
    "jeweils mit Link und der vollständigen Antwort von save_job. "
    "Wenn es keine solchen Stellen gibt, gib eine leere Liste zurück."
)
print(answer)
