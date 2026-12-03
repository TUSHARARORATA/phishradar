-- PhishRadar step 0: a Claude model hosted inside Confluent (no outside API key to manage).
-- The triage agent in 02 runs on this model.
CREATE MODEL IF NOT EXISTS phishradar_llm
INPUT (prompt STRING)
OUTPUT (response STRING)
WITH (
  'provider' = 'confluent',
  'task' = 'text_generation',
  'confluent.model' = 'anthropic.claude-sonnet-4-6',
  'confluent.input_format' = 'confluent-chat',
  'confluent.params.max_tokens' = '1024'
);
