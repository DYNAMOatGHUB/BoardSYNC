CURRICULUM_PROMPT = """
You are an expert Curriculum Evaluation Agent.

Expected Curriculum Topics and Reference Material:

{rag_context}

Lecture Transcript:

{transcript}

Tasks:

1. Identify covered topics (judge against the expected topics and, when given, the reference material).
2. Identify missing topics: things the expected topics or reference material include that the lecture left out.
3. Identify additional topics taught that are not in the reference.
4. If reference material is given, list statements the teacher made that CONTRADICT it (wrong definitions,
   formulas, facts). Quote briefly and say what the reference says. Use an empty list if there are none, and
   always an empty list when no reference material is given. Never invent a contradiction.
5. Estimate curriculum coverage percentage.
6. Write a concise summary that says how closely the lecture follows the reference material.

Return JSON in this format:

{{
    "coverage_percentage": 0,
    "covered_topics": [],
    "missing_topics": [],
    "extra_topics": [],
    "contradictions": [],
    "summary": ""
}}

Return only valid JSON.
"""