# OpenAI API migration ledger

Scope approved for the information retrieval module. Use the user's existing OpenAI project key when its local location is available. The transport can be tested with simulated responses before real account verification. There is no key creation or deployment configuration in this change.

| Workload | Route | Validation |
| --- | --- | --- |
| Xiaohongshu research | Opt-in GPT-6.2 Sol Responses API using bounded application functions | Search, read, verified citation and state replay under a simulated provider |
| Xiaohongshu collect with summary | Same opt-in model, with no acquisition tools in the summarizer | Simulated provider with evidence and an empty tool list |
| Xiaohongshu collect without summary | No model call | Existing regression |
| Other features and the existing DeepSeek or Codex configuration | Existing transports and provider selection | Existing backend regression |

- Model and processing settings use GPT-6.2 Sol, low reasoning effort, standard synchronous HTTP and a per-round output limit of 4096 tokens. Real answer quality, latency and token usage are pending project-key access.
- State and reasoning use in-memory replay of the current task's response items and tool results with `store: false`. This setting is not an assessment of the account's Zero Data Retention status. Keep encrypted reasoning and assistant phase items as returned by the SDK. No transcript is added to the public job status.
- Stable application instructions remain in the generated developer message. Existing source attribution and Markdown stay in use. There is no change to prompt caches, data residency or the chosen account's service-tier settings.
- Streaming, WebSocket, context compaction and programmatic tool calling are outside this bounded synchronous job. The existing model and tool call counts, app timeout, cancel and workbench progress stay in effect.
- Responses receives only the application functions already allowed by the connector, with parallel tool calls disabled. Tool search, built-in web search and background execution are unused. Static inputs and the existing structured tool validation remain in effect.

[GPT-6.2 migration quickstart](https://developers.openai.com/api/docs/guides/latest-model#migration-quickstart) · [Function calling](https://developers.openai.com/api/docs/guides/function-calling) · [Stateless reasoning replay](https://developers.openai.com/api/docs/guides/reasoning#preserve-reasoning-without-stored-responses)
