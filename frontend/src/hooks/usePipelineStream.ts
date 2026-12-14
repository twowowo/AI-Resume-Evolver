/**
 * usePipelineStream — 一键流水线 SSE 流式 Hook
 *
 * 对接后端 POST /api/v1/resume/optimize (ONE_CLICK 模式)
 * 事件帧序列: radar_init → resume_stream → final → done
 *
 * 返回:
 *   - startPipeline(resume, jd) → 点火流式连接
 *   - state → PipelineStreamState 全量快照
 *   - isStreaming / abort
 */

"use client";

import { useState, useRef, useCallback } from "react";
import { parseSSEStream } from "@/lib/sse-parser";
import { streamRequest } from "@/lib/api";
import { useAuth } from "@/contexts/AuthContext";
import type { NodeLog } from "./useAgentStream";
import type {
  RadarInitFrame,
  RadarScores,
  ResumeStreamFrame,
  FinalFrame,
  StressTestQuestion,
  VisualPayload,
  PipelineStreamState,
} from "@/types/sse";

function uuid(): string {
  try {
    return crypto.randomUUID();
  } catch {
    return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
      const r = (Math.random() * 16) | 0;
      return (c === "x" ? r : (r & 0x3) | 0x8).toString(16);
    });
  }
}

/** /api/v1/resume/chat 的终帧负载（无 score_improvement 等一键模式字段） */
interface ChatFinalFrame {
  optimized_resume_radar?: RadarScores;
  optimized_resume_text?: string;
  stress_test_questions?: StressTestQuestion[];
  internal_monologue?: string;
  visual_payload?: VisualPayload;
  session_id?: string;
}

const INITIAL_STATE: PipelineStreamState = {
  phase: "idle",
  originalRadar: null,
  diagnosis: null,
  optimizedText: "",
  optimizedRadar: null,
  questions: [],
  monologue: "",
  scoreImprovement: 0,
  displayScoreChange: true,
  circuitBreakerTriggered: false,
  sessionId: "",
  error: null,
  visualPayload: null,
};

export function usePipelineStream() {
  const { user } = useAuth();
  const [state, setState] = useState<PipelineStreamState>(INITIAL_STATE);
  const [isStreaming, setIsStreaming] = useState(false);
  const [isGenerated, setIsGenerated] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  // ── 交互编辑（/api/v1/resume/chat）聊天状态 ──
  const [chatLogs, setChatLogs] = useState<NodeLog[]>([]);
  const [isChatting, setIsChatting] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const chatAbortRef = useRef<AbortController | null>(null);
  const sessionIdRef = useRef("");

  const startPipeline = useCallback(
    async (resumeText: string, jdText: string) => {
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      // 新优化 → 清空旧会话的聊天记录与 id
      chatAbortRef.current?.abort();
      setChatLogs([]);
      setChatError(null);
      setIsChatting(false);
      sessionIdRef.current = "";

      setIsStreaming(true);
      setIsGenerated(false);
      setState(INITIAL_STATE);

      try {
        const response = await streamRequest("/api/v1/resume/optimize", {
          method: "POST",
          body: JSON.stringify({
            resume_text: resumeText,
            jd_text: jdText,
            mode: "one_click",
            user_id: user?.username ?? "",
          }),
          signal: controller.signal,
        });

        if (!response.body) {
          throw new Error("后端未返回 ReadableStream body");
        }

        for await (const frame of parseSSEStream(
          response.body,
          controller.signal
        )) {
          switch (frame.event) {
            case "radar_init": {
              const d = frame.data as RadarInitFrame;
              setState((prev) => ({
                ...prev,
                phase: "radar_init",
                originalRadar: d.original_resume_radar,
                diagnosis: d.diagnosis ?? null,
              }));
              break;
            }

            case "resume_stream": {
              const d = frame.data as ResumeStreamFrame;
              setState((prev) => ({
                ...prev,
                phase: "resume_stream",
                optimizedText: d.optimized_resume_text,
                visualPayload: d.visual_payload ?? prev.visualPayload,
              }));
              break;
            }

            case "final": {
              const d = frame.data as FinalFrame;
              setState((prev) => ({
                ...prev,
                phase: "final",
                optimizedRadar: d.optimized_resume_radar,
                optimizedText: d.optimized_resume_text,
                questions: d.stress_test_questions,
                monologue: d.internal_monologue,
                scoreImprovement: d.score_improvement,
                displayScoreChange: d.display_score_change ?? true,
                circuitBreakerTriggered: d.circuit_breaker_triggered ?? false,
                sessionId: d.session_id,
                visualPayload: d.visual_payload ?? prev.visualPayload,
              }));
              sessionIdRef.current = d.session_id;
              break;
            }

            case "done":
              setState((prev) => ({ ...prev, phase: "done" }));
              setIsGenerated(true);
              break;

            case "error":
              setState((prev) => ({
                ...prev,
                phase: "error",
                error: (frame.data as { error?: string })?.error ?? "未知异常",
              }));
              break;
          }
        }
      } catch (err: unknown) {
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        setState((prev) => ({
          ...prev,
          phase: "error",
          error: err instanceof Error ? err.message : "未知流异常",
        }));
      } finally {
        setIsStreaming(false);
      }
    },
    []
  );

  const abort = useCallback(() => {
    abortRef.current?.abort();
  }, []);

  /**
   * 交互编辑 —— 在一键优化的会话 checkpoint 上续跑 chat_editor。
   * 帧：status（进度）/ resume_stream（简历全文）/ final（终评+压测题）/ done / error
   */
  const startChat = useCallback(async (userMessage: string) => {
    const threadId = sessionIdRef.current;
    if (!threadId) {
      setChatError("会话尚未建立，请先完成一键优化");
      return;
    }

    chatAbortRef.current?.abort();
    const controller = new AbortController();
    chatAbortRef.current = controller;

    setIsChatting(true);
    setChatError(null);
    setChatLogs((prev) => [
      ...prev,
      {
        id: uuid(),
        nodeName: "user",
        msgType: "HumanMessage",
        content: userMessage,
        toolCalls: [],
        timestamp: Date.now(),
      },
    ]);

    let lastStatus = "";

    try {
      const response = await streamRequest("/api/v1/resume/chat", {
        method: "POST",
        body: JSON.stringify({ thread_id: threadId, user_message: userMessage }),
        signal: controller.signal,
      });

      if (!response.body) {
        throw new Error("后端未返回 ReadableStream body");
      }

      for await (const frame of parseSSEStream(response.body, controller.signal)) {
        switch (frame.event) {
          case "status": {
            const d = frame.data as { node_status?: string };
            const status = d?.node_status?.trim();
            if (!status || status === lastStatus) break;
            lastStatus = status;
            setChatLogs((prev) => [
              ...prev,
              {
                id: uuid(),
                nodeName: "chat_editor",
                msgType: "SystemNotification",
                content: status,
                toolCalls: [],
                timestamp: Date.now(),
              },
            ]);
            break;
          }

          case "resume_stream": {
            const d = frame.data as {
              optimized_resume_text?: string;
              visual_payload?: VisualPayload;
            };
            setState((prev) => ({
              ...prev,
              phase: "resume_stream",
              optimizedText: d.optimized_resume_text ?? prev.optimizedText,
              visualPayload: d.visual_payload ?? prev.visualPayload,
            }));
            break;
          }

          case "final": {
            const d = frame.data as ChatFinalFrame;
            setState((prev) => ({
              ...prev,
              phase: "final",
              optimizedRadar: d.optimized_resume_radar ?? prev.optimizedRadar,
              optimizedText: d.optimized_resume_text || prev.optimizedText,
              questions: d.stress_test_questions ?? prev.questions,
              monologue: d.internal_monologue || prev.monologue,
              visualPayload: d.visual_payload ?? prev.visualPayload,
              sessionId: d.session_id ?? prev.sessionId,
            }));
            if (d.session_id) sessionIdRef.current = d.session_id;
            const total = d.optimized_resume_radar?.total_score;
            setChatLogs((prev) => [
              ...prev,
              {
                id: uuid(),
                nodeName: "chat_editor",
                msgType: "AIMessage",
                content:
                  typeof total === "number"
                    ? `✅ 本轮精修完成，当前终评 **${total}/100**。右侧简历看板与导出已同步更新。`
                    : "✅ 本轮精修完成，右侧简历看板与导出已同步更新。",
                toolCalls: [],
                timestamp: Date.now(),
              },
            ]);
            break;
          }

          case "error": {
            setChatError(
              (frame.data as { error?: string })?.error ?? "交互编辑异常"
            );
            break;
          }

          default:
            break;
        }
      }
    } catch (err: unknown) {
      if (err instanceof DOMException && err.name === "AbortError") {
        return;
      }
      setChatError(err instanceof Error ? err.message : "未知流异常");
    } finally {
      setIsChatting(false);
    }
  }, []);

  const abortChat = useCallback(() => {
    chatAbortRef.current?.abort();
  }, []);

  return {
    state,
    isStreaming,
    isGenerated,
    startPipeline,
    abort,
    chatLogs,
    isChatting,
    chatError,
    startChat,
    abortChat,
  };
}
