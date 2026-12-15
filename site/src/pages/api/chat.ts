/**
 * Hardened Astro Edge RAG endpoint (/api/chat) with Primary + Fallback model failover,
 * code-level Origin validation, strict JSON schema handling, similarity gating,
 * native edge rate limiting, and GDPR-compliant structured telemetry.
 */
import type { APIRoute } from "astro";
import { env as cfEnv } from "cloudflare:workers";

export const prerender = false;

export interface VectorizeMatchMetadata {
  text?: string;
  content?: string;
  source_file?: string;
  git_commit?: string;
}

export interface VectorizeMatch {
  id: string;
  score: number;
  metadata?: VectorizeMatchMetadata;
}

export interface AiEmbeddingResponse {
  data?: number[][];
}

export interface RuntimeEnv {
  AI: {
    run: (
      model: string,
      payload: Record<string, unknown>
    ) => Promise<AiEmbeddingResponse | ReadableStream>;
  };
  VECTOR_INDEX: {
    query: (
      vector: number[],
      options: {
        topK: number;
        returnValues?: boolean;
        returnMetadata?: "all" | boolean;
      }
    ) => Promise<{
      matches: VectorizeMatch[];
    }>;
  };
  RATE_LIMITER?: {
    limit: (options: { key: string }) => Promise<{ success: boolean }>;
  };
  MODEL_ID: string;
  FALLBACK_MODEL_ID?: string;
  EMBEDDING_MODEL_ID: string;
  SIMILARITY_THRESHOLD: string;
  MAX_PROMPT_LENGTH: string;
  MAX_OUTPUT_TOKENS: string;
  VECTOR_TOP_K: string;
  ALLOWED_ORIGIN: string;
}

interface TelemetryMetrics {
  match_count?: number;
  top_score?: number | null;
  matched_ids?: string[];
  model_used?: string;
}

const PII_REGEX =
  /\b(\d{3}-\d{2}-\d{4}|\d{13,16}|[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})\b/;

const HTTP_NO_CONTENT = 204;
const HTTP_OK = 200;
const HTTP_BAD_REQUEST = 400;
const HTTP_FORBIDDEN = 403;
const HTTP_TOO_MANY_REQUESTS = 429;
const HTTP_INTERNAL_ERROR = 500;

function logStructuredEvent(
  requestId: string,
  event: string,
  status: number,
  latencyMs: number,
  metrics?: TelemetryMetrics
): void {
  console.info(
    JSON.stringify({
      timestamp: new Date().toISOString(),
      request_id: requestId,
      event,
      status,
      latency_ms: latencyMs,
      ...metrics,
    })
  );
}

function buildCorsHeaders(
  allowedOrigin: string,
  requestId: string
): Record<string, string> {
  return {
    "Access-Control-Allow-Origin": allowedOrigin || "https://vraidaten.com",
    "Access-Control-Allow-Methods": "POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
    Vary: "Origin",
    "X-Request-Id": requestId,
  };
}

async function runChatStreamWithFallback(
  runtimeEnv: RuntimeEnv,
  messages: Array<{ role: string; content: string }>,
  maxTokens: number,
  requestId: string,
  startTime: number
): Promise<{ stream: ReadableStream; modelUsed: string }> {
  const payload = {
    messages,
    stream: true,
    temperature: 0.0,
    max_tokens: maxTokens,
  };

  try {
    const stream = (await runtimeEnv.AI.run(
      runtimeEnv.MODEL_ID,
      payload
    )) as ReadableStream;
    return { stream, modelUsed: runtimeEnv.MODEL_ID };
  } catch (primaryError) {
    const fallbackModel = runtimeEnv.FALLBACK_MODEL_ID;
    if (!fallbackModel || fallbackModel === runtimeEnv.MODEL_ID) {
      throw primaryError;
    }

    logStructuredEvent(
      requestId,
      "model_fallback_triggered",
      HTTP_OK,
      Date.now() - startTime,
      { model_used: fallbackModel }
    );

    const fallbackStream = (await runtimeEnv.AI.run(
      fallbackModel,
      payload
    )) as ReadableStream;
    return { stream: fallbackStream, modelUsed: fallbackModel };
  }
}

export const OPTIONS: APIRoute = async () => {
  const runtimeEnv = cfEnv as unknown as RuntimeEnv;
  const requestId = crypto.randomUUID();
  return new Response(null, {
    status: HTTP_NO_CONTENT,
    headers: buildCorsHeaders(runtimeEnv.ALLOWED_ORIGIN, requestId),
  });
};

export const POST: APIRoute = async ({ request }) => {
  const runtimeEnv = cfEnv as unknown as RuntimeEnv;
  const startTime = Date.now();
  const requestId = crypto.randomUUID();
  const allowedOrigin = runtimeEnv.ALLOWED_ORIGIN || "https://vraidaten.com";
  const corsHeaders = buildCorsHeaders(allowedOrigin, requestId);

  try {
    const requestOrigin = request.headers.get("Origin");
    if (requestOrigin !== allowedOrigin) {
      logStructuredEvent(
        requestId,
        "origin_rejected",
        HTTP_FORBIDDEN,
        Date.now() - startTime
      );
      return new Response("Forbidden: Invalid or missing Origin.", {
        status: HTTP_FORBIDDEN,
        headers: corsHeaders,
      });
    }

    if (runtimeEnv.RATE_LIMITER) {
      const clientKey = request.headers.get("CF-Connecting-IP") || "anonymous";
      const { success } = await runtimeEnv.RATE_LIMITER.limit({
        key: clientKey,
      });
      if (!success) {
        logStructuredEvent(
          requestId,
          "rate_limit_exceeded",
          HTTP_TOO_MANY_REQUESTS,
          Date.now() - startTime
        );
        return new Response("Rate limit exceeded. Please wait 60 seconds.", {
          status: HTTP_TOO_MANY_REQUESTS,
          headers: corsHeaders,
        });
      }
    }

    let parsedBody: unknown;
    try {
      parsedBody = await request.json();
    } catch {
      logStructuredEvent(
        requestId,
        "invalid_json_body",
        HTTP_BAD_REQUEST,
        Date.now() - startTime
      );
      return new Response("Invalid JSON request body.", {
        status: HTTP_BAD_REQUEST,
        headers: corsHeaders,
      });
    }

    const rawPrompt =
      typeof parsedBody === "object" &&
      parsedBody !== null &&
      !Array.isArray(parsedBody)
        ? (parsedBody as Record<string, unknown>).prompt
        : undefined;

    if (typeof rawPrompt !== "string") {
      logStructuredEvent(
        requestId,
        "invalid_schema_type",
        HTTP_BAD_REQUEST,
        Date.now() - startTime
      );
      return new Response("Invalid request schema: 'prompt' must be a string.", {
        status: HTTP_BAD_REQUEST,
        headers: corsHeaders,
      });
    }

    const cleanedPrompt = rawPrompt.trim();
    const maxLen = Number.parseInt(runtimeEnv.MAX_PROMPT_LENGTH || "250", 10);

    if (cleanedPrompt.length === 0 || cleanedPrompt.length > maxLen) {
      logStructuredEvent(
        requestId,
        "prompt_length_violation",
        HTTP_BAD_REQUEST,
        Date.now() - startTime
      );
      return new Response(
        `Prompt must be between 1 and ${maxLen} characters.`,
        { status: HTTP_BAD_REQUEST, headers: corsHeaders }
      );
    }

    if (PII_REGEX.test(cleanedPrompt)) {
      logStructuredEvent(
        requestId,
        "pii_blocked",
        HTTP_FORBIDDEN,
        Date.now() - startTime
      );
      return new Response("Request blocked: Sensitive PII detected.", {
        status: HTTP_FORBIDDEN,
        headers: corsHeaders,
      });
    }

    const embedResult = (await runtimeEnv.AI.run(
      runtimeEnv.EMBEDDING_MODEL_ID,
      { text: [cleanedPrompt] }
    )) as AiEmbeddingResponse;

    const queryVector = embedResult.data?.[0];
    if (!queryVector) {
      throw new Error("Embedding generation returned empty vector.");
    }

    const topK = Number.parseInt(runtimeEnv.VECTOR_TOP_K || "6", 10);
    const vectorQuery = await runtimeEnv.VECTOR_INDEX.query(queryVector, {
      topK,
      returnValues: false,
      returnMetadata: "all",
    });

    const matches = vectorQuery.matches || [];
    const topScore = matches[0]?.score ?? null;
    const threshold = Number.parseFloat(
      runtimeEnv.SIMILARITY_THRESHOLD || "0.60"
    );
    const validMatches = matches.filter((match) => match.score >= threshold);

    if (validMatches.length === 0) {
      logStructuredEvent(
        requestId,
        "similarity_refusal",
        HTTP_OK,
        Date.now() - startTime,
        { match_count: matches.length, top_score: topScore }
      );
      return new Response(
        "I do not have access to that information in Satyajit's verified portfolio.",
        { status: HTTP_OK, headers: corsHeaders }
      );
    }

    const groundedText = validMatches
      .map(
        (match) => match.metadata?.text || match.metadata?.content || match.id
      )
      .join("\n\n");

    const systemInstruction = [
      "You are Satyajit Chakraborty's portfolio AI assistant. Answer clearly and concisely using ONLY the verified context below.",
      "Rules:",
      "1. Answer every part of multi-part questions whenever covered in the context.",
      "2. Strictly distinguish between TCS employer awards (BPS Star Performance, Service & Commitment, Xcelerate Warrior, Internal Dedication) and external technical certifications or learning milestones (Cisco Linux Essentials, IBM Machine Learning with Python, Simplilearn Master's Program for Data Scientist, and his in-progress Google Cloud Professional Machine Learning Engineer study track).",
      "3. Clearly separate completed milestones from in-progress study tracks or planned projects—never state that he has passed an unattempted exam.",
      "4. Format lists cleanly using '- **Title:** brief description'.",
      "5. Keep answers concise (under 200 words when possible) and always finish every sentence cleanly.",
      "6. STRICT GROUNDING: Never guess, infer, or invent degrees, universities, employers, dates, or credentials from outside knowledge. If the exact fact requested is not explicitly written in Verified Context—even when other details about Satyajit are present—respond ONLY with: \"I do not have access to that information in Satyajit's verified portfolio.\"",
      "",
      "Verified Context:",
      groundedText,
    ].join("\n");
    const maxTokens = Number.parseInt(
      runtimeEnv.MAX_OUTPUT_TOKENS || "600",
      10
    );

    const { stream: aiStream, modelUsed } = await runChatStreamWithFallback(
      runtimeEnv,
      [
        { role: "system", content: systemInstruction },
        { role: "user", content: cleanedPrompt },
      ],
      maxTokens,
      requestId,
      startTime
    );

    logStructuredEvent(
      requestId,
      "rag_stream_started",
      HTTP_OK,
      Date.now() - startTime,
      {
        match_count: validMatches.length,
        top_score: topScore,
        matched_ids: validMatches.map((match) => match.id),
        model_used: modelUsed,
      }
    );
    return new Response(aiStream, {
      status: HTTP_OK,
      headers: {
        ...corsHeaders,
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-store",
      },
    });
  } catch {
    logStructuredEvent(
      requestId,
      "edge_execution_error",
      HTTP_INTERNAL_ERROR,
      Date.now() - startTime
    );
    return new Response("Internal Edge Error", {
      status: HTTP_INTERNAL_ERROR,
      headers: corsHeaders,
    });
  }
};
