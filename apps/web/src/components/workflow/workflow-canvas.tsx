"use client";

import React, { useMemo } from "react";
import {
  Background,
  Controls,
  Edge,
  Handle,
  MarkerType,
  MiniMap,
  Node,
  NodeProps,
  Position,
  ReactFlow,
} from "@xyflow/react";
import {
  CheckCircle2,
  Clock,
  Loader2,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { WorkflowNodeMeta } from "@/types/apila";
import { WORKFLOW_EDGES, WORKFLOW_NODES } from "@/lib/mock-data/apila-data";
import { useIntel } from "@/components/shell/intel-context";

type ApilaNode = Node<WorkflowNodeMeta & Record<string, unknown>, "apilaStage">;

function StageNode({ data, selected }: NodeProps<ApilaNode>) {
  const statusStyles: Record<string, string> = {
    succeeded: "border-[#10b981]/50 bg-[#0d1f1d]",
    running: "border-[#3b82f6] bg-[#10203e] shadow-[0_0_24px_-6px_rgba(59,130,246,0.55)]",
    awaiting: "border-[#7c3aed]/60 bg-[#1a1333]",
    failed: "border-[#ef4444]/60 bg-[#251015]",
    retrying: "border-[#f59e0b]/60 bg-[#23190b]",
    pending: "border-[#1e2942] bg-[#0d1322]",
  };

  const icon = {
    succeeded: <CheckCircle2 className="h-3.5 w-3.5 text-[#34d399]" />,
    running: <Loader2 className="h-3.5 w-3.5 text-[#60a5fa] animate-spin" />,
    awaiting: <ShieldAlert className="h-3.5 w-3.5 text-[#c4b5fd]" />,
    failed: <XCircle className="h-3.5 w-3.5 text-[#f87171]" />,
    retrying: <Clock className="h-3.5 w-3.5 text-[#fbbf24]" />,
    pending: <Clock className="h-3.5 w-3.5 text-[#64748b]" />,
  }[data.status];

  return (
    <div
      className={cn(
        "w-[176px] rounded-xl border px-3 py-2.5 transition-all cursor-pointer",
        statusStyles[data.status] ?? statusStyles.pending,
        selected && "ring-2 ring-[#60a5fa]"
      )}
    >
      <Handle type="target" position={Position.Left} className="!bg-[#475569] !border-0 !w-2 !h-2" />
      <div className="flex items-center justify-between gap-1.5">
        {icon}
        <span className="font-mono text-[10px] text-[#94a3b8] tabular-nums">{data.duration}</span>
      </div>
      <div className="mt-1.5 text-xs font-semibold text-[#f1f5f9] leading-tight">
        {data.label}
      </div>
      <div className="mt-0.5 truncate text-[10px] text-[#94a3b8]">{data.agents}</div>
      {data.findingsCount > 0 && (
        <div className="mt-1.5 inline-flex rounded bg-white/5 px-1.5 py-0.5 font-mono text-[10px] text-[#93c5fd]">
          {data.findingsCount} findings
        </div>
      )}
      <Handle type="source" position={Position.Right} className="!bg-[#475569] !border-0 !w-2 !h-2" />
    </div>
  );
}

const nodeTypes = { apilaStage: StageNode };

export interface LiveWorkflowStageInput {
  id: string;
  stage: string;
  agents: string[];
  progress_pct: number;
  status: string;
  duration?: string;
  findingsCount?: number;
}

function mapStatus(raw: string): WorkflowNodeMeta["status"] {
  if (raw === "succeeded" || raw === "completed") return "succeeded";
  if (raw === "running" || raw === "in_progress") return "running";
  if (raw === "failed" || raw === "error") return "failed";
  if (raw === "retrying") return "retrying";
  if (raw === "awaiting" || raw === "awaiting_approval") return "awaiting";
  return "pending";
}

function prettyLabel(stage: string): string {
  return stage
    .replace(/_/g, " ")
    .replace(/\b\w/g, (m) => m.toUpperCase());
}

export function WorkflowCanvas({
  liveNodes,
  reworkCount = 0,
}: {
  liveNodes?: LiveWorkflowStageInput[] | null;
  reworkCount?: number;
}) {
  const { openIntel } = useIntel();
  const [showMiniMap, setShowMiniMap] = React.useState(false);

  const { nodes, edges } = useMemo(() => {
    if (liveNodes && liveNodes.length > 0) {
      const builtNodes: ApilaNode[] = liveNodes.map((n, idx) => {
        const col = idx % 5;
        const row = Math.floor(idx / 5);
        const meta: WorkflowNodeMeta = {
          id: n.id,
          label: prettyLabel(n.stage),
          stage: n.stage,
          agents: n.agents.join(", "),
          status: mapStatus(n.status),
          duration: n.duration ?? `${n.progress_pct}%`,
          summary: `Live stage "${n.stage}" (${n.status}) · assigned roles: ${n.agents.join(", ")}`,
          findingsCount: n.findingsCount ?? 0,
          position: { x: col * 215 + 40, y: row * 175 + 30 },
        };
        return {
          id: n.id,
          type: "apilaStage",
          position: meta.position,
          data: { ...meta },
        };
      });

      const builtEdges: Edge[] = liveNodes.slice(0, -1).map((n, idx) => {
        const next = liveNodes[idx + 1];
        const isActive = n.status === "succeeded" && next.status === "running";
        return {
          id: `live-e-${idx}`,
          source: n.id,
          target: next.id,
          animated: isActive,
          type: idx === 4 ? "smoothstep" : "default",
          style: {
            stroke: n.status === "succeeded" ? "#10b981" : "#3b4d70",
            strokeWidth: 1.5,
          },
          markerEnd: {
            type: MarkerType.ArrowClosed,
            color: n.status === "succeeded" ? "#10b981" : "#4b628f",
          },
        };
      });

      if (reworkCount > 0 && liveNodes.length >= 7) {
        builtEdges.push({
          id: "live-rework",
          source: liveNodes[6].id,
          target: liveNodes[4].id,
          label: `Targeted Rework ×${reworkCount}`,
          animated: true,
          type: "smoothstep",
          style: { stroke: "#f59e0b", strokeWidth: 1.5, strokeDasharray: "5 4" },
          labelStyle: { fill: "#fcd34d", fontSize: 10, fontWeight: 600 },
          labelBgStyle: { fill: "#1d1709", fillOpacity: 0.9 },
          markerEnd: { type: MarkerType.ArrowClosed, color: "#f59e0b" },
        });
      }

      return { nodes: builtNodes, edges: builtEdges };
    }

    const fallbackNodes: ApilaNode[] = WORKFLOW_NODES.map((n) => ({
      id: n.id,
      type: "apilaStage",
      position: n.position,
      data: { ...n },
    }));
    const fallbackEdges: Edge[] = WORKFLOW_EDGES.map((e) => ({
      id: e.id,
      source: e.source,
      target: e.target,
      label: e.label,
      animated: e.id === "e15" || e.id === "e-rework",
      type: e.dashed ? "smoothstep" : "default",
      style: e.dashed
        ? { stroke: "#f59e0b", strokeWidth: 1.5, strokeDasharray: "5 4" }
        : { stroke: "#3b4d70", strokeWidth: 1.5 },
      labelStyle: { fill: "#fcd34d", fontSize: 10, fontWeight: 600 },
      labelBgStyle: { fill: "#1d1709", fillOpacity: 0.9 },
      markerEnd: {
        type: MarkerType.ArrowClosed,
        color: e.dashed ? "#f59e0b" : "#4b628f",
      },
    }));
    return { nodes: fallbackNodes, edges: fallbackEdges };
  }, [liveNodes, reworkCount]);

  return (
    <div className="relative h-[470px] w-full rounded-xl border border-[#1e2942] bg-[#080d18] overflow-hidden">
      <button
        type="button"
        onClick={() => setShowMiniMap((s) => !s)}
        className="absolute right-3 top-3 z-10 rounded-lg border border-[#2c3b5e] bg-[#0d1322]/90 px-2.5 py-1 text-[11px] font-medium text-[#cbd5e1] backdrop-blur hover:border-[#3b82f6]/60 hover:text-white cursor-pointer"
      >
        {showMiniMap ? "Hide Map" : "MiniMap"}
      </button>
      <ReactFlow
        key={liveNodes && liveNodes.length > 0 ? `live-${liveNodes.length}` : "demo"}
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        fitView
        fitViewOptions={{ padding: 0.2 }}
        minZoom={0.35}
        maxZoom={1.6}
        onNodeClick={(_, node) => openIntel({ kind: "node", data: node.data })}
      >
        <Background color="#1a243b" gap={24} size={1} />
        <Controls />
        {showMiniMap && (
          <MiniMap
            nodeColor={(n) => {
              const st = (n.data as unknown as WorkflowNodeMeta)?.status;
              if (st === "succeeded") return "#10b981";
              if (st === "running") return "#3b82f6";
              if (st === "awaiting") return "#7c3aed";
              if (st === "failed") return "#ef4444";
              return "#475569";
            }}
          />
        )}
      </ReactFlow>
    </div>
  );
}
