# LiteRT-LM evaluation — 2026-12-18

## Scope and provenance
User-run experiments on Apple M5 Max, macOS, LiteRT-LM CLI 0.21.0 (pip upgrade reported already installed; pip check clean). Results transcribed from the session, not independently rerun. No NPU support demonstrated for either model. Earlier 26B throughput ~77 tokens/s is historical and not directly comparable.

## Model migration
Old 26B artifact: runtime minimum 0.19.1, 8192 context, thinking/function calling YES, speculative NO. New artifacts:
- https://huggingface.co/litert-community/gemma-4-26B-A4B-it-litert-lm
- https://huggingface.co/litert-community/gemma-4-12B-it-litert-lm

Import commands (remove old artifacts only after deciding to replace them; destructive deletion is not required for testing under new aliases):
```sh
LITERT="$HOME/litert/.venv/bin/litert-lm"
"$LITERT" import --from-huggingface-repo=litert-community/gemma-4-26B-A4B-it-litert-lm gemma-4-26B-A4B-it.litertlm gemma4-26b
"$LITERT" import --from-huggingface-repo=litert-community/gemma-4-12B-it-litert-lm gemma-4-12B-it.litertlm gemma4-12b
```
| describe field | 26B-A4B | 12B |
|---|---|---|
| Disk size | 15.7 GiB | 6.4 GiB |
| Max context | 65539 | 131071 |
| Dynamic context | YES | YES |
| Minimum runtime | 0.20.0 | NOT SET |
| Thinking metadata | YES | NO (contradicted by CLI experiment) |
| Function calling metadata | YES | NO (not yet tested) |
| Speculative decoding | YES | YES |
| Vision token budget | 1120 | 1120 |
| Modalities | text/vision | text/vision/audio |
| Backends | CPU/GPU | CPU/GPU |
| Default backend | CPU | CPU |

Disk size is not measured peak RAM. No claim that full advertised context works on GPU.

## Experimental local configuration
Installed skill config: ~/.agents/skills/local-gemma/litert-config.json. Back up before edits; pip freeze also captured locally. This is a proposed working configuration, not repository defaults or verified HTTP deployment:
```json
{"models":{"gemma4-26b":{"backend":"gpu","vision_backend":"gpu","max_num_tokens":32768,"thinking":true,"thinking_budget":4096,"speculative_decoding":"adaptive"},"gemma4-12b":{"backend":"gpu","vision_backend":"gpu","max_num_tokens":32768,"thinking":true,"thinking_budget":4096,"speculative_decoding":"adaptive"}}}
```
12B was initially configured with thinking false / budget 0; enabling it was proposed after CLI tests. Server config parser recognizes speculative_decoding, gpu_decode_steps_per_sync and thinking_budget. Serve util sets use_ringbuffers_local_attention=True. Verify actual server config path and restart if changing static config.

## Performance
Real prompt: Implement a lock-free single-producer single-consumer ring buffer in C++20. Provide complete compilable code, unit tests, memory ordering explanations, edge cases, and performance considerations. Target approximately 1500 words.

```sh
LITERT="$HOME/litert/.venv/bin/litert-lm"
PROMPT="Implement a lock-free single-producer single-consumer ring buffer in C++20. Provide complete compilable code, unit tests, memory ordering explanations, edge cases, and performance considerations. Target approximately 1500 words."
for model in gemma4-26b gemma4-12b; do
  for mode in off on adaptive; do
    "$LITERT" benchmark "$model" --backend gpu --prefill-tokens 0 --decode-tokens 0 --prompt "$PROMPT" --max-num-tokens 32768 --speculative-decoding "$mode" --ringbuffers-local-attention true --cache disk --runs 3
  done
done
```
Warmup plus 3 iterations per combination.
| Model | Speculative | Prefill t/s | Decode t/s | Init s | TTFT s | Init-to-first-token s |
|---|---|---:|---:|---:|---:|---:|
|26B|off|4.17|65.82|0.8556|1.2755|9.6677|
|26B|on|4.01|93.87|2.0330|1.3355|5.5790|
|26B|adaptive|3.90|94.40|1.0041|1.3495|3.5573|
|12B|off|7.65|31.00|11.2601|0.7205|12.5705|
|12B|on|7.95|66.82|1.0160|0.6834|2.4430|
|12B|adaptive|7.97|67.89|0.6035|0.6598|2.1254|

Adaptive vs off: +43.4% 26B, +119% 12B. 26B adaptive ~39% faster than 12B adaptive; sparse MoE vs dense architecture is a plausible contributor, not isolated experimentally. Adaptive recommended provisionally; on/adaptive differences are small and no variance reported. Output lengths and quality were not controlled. Prefill numbers are anomalous; do not compare to synthetic prefill. Earlier synthetic 26B off (2048 prefill, 512 decode, 32K cache): 775.74 prefill t/s, 66.13 decode t/s, init 25.7592s, TTFT 2.6682s, init-to-first-token 36.4876s. Speculative on rejected synthetic benchmark because padding and decoding beyond stop skew draft acceptance. Real prompt with -p 0 -d 0 required. Local logs named litert-benchmark-real-*.log.

## GPU allocation failure
12B run without explicit max-num-tokens failed during WebGPU graph initialization: requested 4294967296 bytes, max 4294967295, shape {bhwdc,{1,1,16384,1,131071}}, float16. Subsequent FULLY_CONNECTED prepare failure. Not evidence of total RAM exhaustion or unsupported thinking. Repeating with --max-num-tokens 32768 --ringbuffers-local-attention true succeeded. Root cause and maximum usable context remain unverified; 32K configured cache is not proof of actual 32K prompt processing.

## Thinking experiment
```sh
for budget in 0 128 512 2048; do
  "$HOME/litert/.venv/bin/litert-lm" run gemma4-12b --backend gpu --max-num-tokens 32768 --ringbuffers-local-attention true --thinking-budget "$budget" --speculative-decoding adaptive --prompt "Find the smallest positive integer divisible by 7 that leaves remainder 1 when divided by 3, 4, 5 and 6."
done
```
All answers 301. 0: no thought block; 128: initial analysis; 512: thought truncated mid-expression, leaked literal <channel|> and duplicated answer; 2048: full derivation and verification. Explicit --thinking true also worked at 2048. Strong evidence of budget control despite describe NO, not exact token accounting or proof of quality gains. Local log gemma12b-thinking-test.log. Investigate channel leakage before strict JSON/tool use.

## HTTP reasoning and tools
Installed source litert_lm_cli/commands/serve/openai_common.py lines 133–193: parse_thinking_config reads top-level reasoning_effort, validates string, lowercases it; none -> disabled/0; minimal, low, medium, high, xhigh -> enabled/-1. Explicit effort overrides config. Absent effort falls back to model thinking/thinking_budget; if both absent returns None; if thinking absent derives from budget != 0; if budget absent uses -1 or 0. TODO b/514760339: Support fine-grained reasoning effort token budget mappings.
Both openai_responses.py and openai_chat_completions.py call parser and pass thinking_config; util.py passes it to conversation setup. Source also contains streaming/nonstream tool_calls conversion and tool result handling. This is code inspection, not end-to-end HTTP proof. Nested Responses reasoning.effort compatibility, actual tool calling on 12B, and engine reuse require tests.

Proposed local mapping (not equivalent to cloud reasoning levels): none=0, minimal=128, low=512, medium=2048, high=4096, xhigh=8192. At measured decode rates, 4096 tokens ~43s (26B) / ~60s (12B), excluding prefill and final answer; actual thinking throughput unknown. Prefer versioned, reversible patch or adapter rather than manual permanent site-packages edit. No runtime patch applied in this session.

## Follow-up priorities
1. Implement and test per-request budget mapping, including Responses compatibility, defaults, invalid values, upgrades/rollback, no unnecessary engine reload.
2. Test function calling for both models, including actual structured call and tool result round trip, streaming and malformed output; investigate channel leakage.
3. Benchmark long real contexts 8K/16K/32K and memory, investigate 128K allocation failure and anomalous prefill.
4. Evaluate quality vs budget on representative engineering tasks with objective tests, repeated trials, total latency and tokens; compare 12B/26B and only then consider harness or parallel agents.
5. Verify Codex/Antigravity integration separately; no claim that current client supports all local endpoints or works without cloud quota.
