"""Build a narrowly scoped Responses adapter from the pinned upstream source."""
from pathlib import Path
import hashlib
import json
import shutil

from common import STATE, private_json

SOURCE = "6b84c95c30fad7f370e0961bf25ab370d4d2a91b"
BASE_IMAGE = "ghcr.io/croffasia/itsaplan-api@sha256:438d004358791a5ed2fb8e1b9caf04a8eedb75efa4e7f0b1905073472356461e"
RELATIVE = "apps/api/src/modules/agents/core/runtime/index.ts"


def patch_runtime(source: str) -> str:
    signature = "async function resolveModel(row: AiAgentRow, sessionId: string): Promise<ModelConfig> {"
    marker = "  const baseUrl = secret.config.baseUrl ? String(secret.config.baseUrl) : null;"
    if source.count(signature) != 1 or source.count(marker) != 1:
        raise ValueError("Pinned upstream runtime changed; refuse an ambiguous patch")
    patched = "import { createOpenAI } from '@ai-sdk/openai';\n" + source
    patched = patched.replace(signature, "async function resolveModel(row: AiAgentRow, sessionId: string): Promise<ModelConfig | ReturnType<ReturnType<typeof createOpenAI>['responses']>> {")
    addition = """
  // This deployment's explicitly configured Responses endpoint only. Other
  // providers and model credentials keep the upstream Mastra routing behavior.
  if (
    provider === 'openai-compatible' &&
    baseUrl && baseUrl === process.env.ACCOUNTING_RESPONSES_BASE_URL &&
    modelId === process.env.ACCOUNTING_RESPONSES_MODEL
  ) {
    return createOpenAI({ baseURL: baseUrl, apiKey: String(secret.config.apiKey ?? '') }).responses(modelId);
  }
"""
    return patched.replace(marker, marker + addition)


def main():
    source = STATE / "sources/itsaplan" / RELATIVE
    context = STATE / "build/itsaplan"
    context.mkdir(parents=True, exist_ok=True, mode=0o700)
    result = patch_runtime(source.read_text())
    (context / "runtime.ts").write_text(result)
    here = Path(__file__).parent
    shutil.copyfile(here / 'itsaplan-audit-overrides.json', context / 'overrides.json')
    lock = here / 'itsaplan.runtime.lock'
    if lock.exists():
        shutil.copyfile(lock, context / 'bun.lock')
    override = "const p=await Bun.file('/app/package.json').json();p.overrides={...p.overrides,...await Bun.file('/tmp/accounting-overrides.json').json()};await Bun.write('/app/package.json',JSON.stringify(p,null,2));"
    (context / "Dockerfile").write_text(
        f"FROM {BASE_IMAGE}\nCOPY overrides.json /tmp/accounting-overrides.json\n"
        + 'RUN bun -e ' + "'" + override.replace("'", "'\"'\"'") + "'\n"
        + ('COPY bun.lock /app/bun.lock\n' if lock.exists() else '')
        + ('RUN bun install --lockfile-only\n' if not lock.exists() else '')
        + 'RUN bun install --production --frozen-lockfile\n'
        + f"COPY runtime.ts /app/{RELATIVE}\n"
        f'LABEL org.opencontainers.image.revision="{SOURCE}" org.easyrent.patch="responses.1"\n')
    private_json(context / "provenance.json", {"source": SOURCE, "base_image": BASE_IMAGE,
                 "runtime_sha256": hashlib.sha256(result.encode()).hexdigest(), "patch": "responses.1"})
    print(json.dumps({"context": str(context), "image": "accounting-itsaplan-api:1.15.0-responses.1"}))


if __name__ == "__main__":
    main()
