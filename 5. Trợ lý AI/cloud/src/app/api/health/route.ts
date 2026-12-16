import { NextResponse } from "next/server";
import { isDbConfigured } from "@/lib/db/client";
import { buildProviderChain } from "@/lib/llm/router";

export async function GET() {
  return NextResponse.json({
    ok: true,
    service: "lan-cloud-orchestrator",
    version: "1.0.0",
    dbConfigured: isDbConfigured(),
    llmProvidersConfigured: buildProviderChain().map((p) => ({
      id: p.id,
      tier: p.tier,
      model: p.model,
    })),
    timestamp: new Date().toISOString(),
  });
}
