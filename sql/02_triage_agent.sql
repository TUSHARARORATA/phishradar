-- PhishRadar step 2: the streaming agent that explains each lookalike candidate.
-- The agent does not decide alone: the rules in 01 pick the candidates, the agent gives a verdict
-- with evidence, and a human analyst still confirms before any takedown.

CREATE AGENT `phish_triage_agent`
USING MODEL `phishradar_llm`
USING PROMPT 'OUTPUT FORMAT - respond with exactly these 4 labeled lines in this order. Plain text only, no markdown or bold.

VERDICT: [LIKELY PHISHING | SUSPICIOUS | LOOKS BENIGN]
BRAND: [the brand the name imitates, or NONE]
EVIDENCE: [2 sentences that cite the exact signals in the input: the name, the ending, the words used]
ACTION: [ALERT BRAND TEAM | ANALYST REVIEW | DISMISS]

You are a brand-protection analyst. You receive one certificate-transparency name that a rule flagged as a possible lookalike of a brand.
Rules of judgement:
1. Only use the signals in the input. Never invent a registration, a takedown, or a fact that is not in the input.
2. A name that mimics a brand with a risky ending (.help, .zip, .top ...) plus a lure word (login, verify, billing ...) is LIKELY PHISHING.
3. A hyphen or a brand word alone is only SUSPICIOUS, so ACTION is ANALYST REVIEW.
4. If the name is clearly the brand or a normal hosting label, answer LOOKS BENIGN and DISMISS.
5. Never say a domain is definitely malicious. Say what the signals show.'
WITH ('max_iterations' = '5');
