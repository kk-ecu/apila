"use client";

import React, { useEffect, useId, useState } from "react";
import { Code2, Copy, Eye } from "lucide-react";
import { Button } from "@/components/ui/primitives";
import { useIntel } from "@/components/shell/intel-context";

export function MermaidViewer({ code, title }: { code: string; title: string }) {
  const reactId = useId().replace(/:/g, "");
  const [svg, setSvg] = useState<string>("");
  const [mode, setMode] = useState<"render" | "source">("render");
  const [error, setError] = useState<string | null>(null);
  const { pushToast, theme } = useIntel();
  const isLight = theme === "light";

  useEffect(() => {
    let cancelled = false;
    async function render() {
      try {
        const mermaid = (await import("mermaid")).default;
        mermaid.initialize({
          startOnLoad: false,
          theme: isLight ? "default" : "dark",
          themeVariables: isLight
            ? {
                darkMode: false,
                background: "#ffffff",
                primaryColor: "#eff6ff",
                primaryTextColor: "#0f172a",
                primaryBorderColor: "#2563eb",
                lineColor: "#64748b",
                secondaryColor: "#f5f3ff",
                tertiaryColor: "#f8fafc",
                fontFamily: "Inter, ui-sans-serif, system-ui, sans-serif",
                fontSize: "12px",
              }
            : {
                darkMode: true,
                background: "#0a0f1c",
                primaryColor: "#172544",
                primaryTextColor: "#f1f5f9",
                primaryBorderColor: "#3b82f6",
                lineColor: "#64748b",
                secondaryColor: "#1e1b4b",
                tertiaryColor: "#0f172a",
                fontFamily: "Inter, ui-sans-serif, system-ui, sans-serif",
                fontSize: "12px",
              },
          securityLevel: "strict",
        });
        const suffix = isLight ? "light" : "dark";
        const { svg: rendered } = await mermaid.render(`apila-${reactId}-${suffix}`, code);
        if (!cancelled) {
          setSvg(rendered);
          setError(null);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to render Mermaid diagram");
        }
      }
    }
    render();
    return () => {
      cancelled = true;
    };
  }, [code, reactId, isLight]);

  return (
    <div className="rounded-xl border border-[#1e2942] bg-[#0a0f1c] overflow-hidden">
      <div className="flex items-center justify-between gap-2 border-b border-[#1e2942] px-3.5 py-2">
        <span className="text-xs font-medium text-[#cbd5e1] truncate">{title}</span>
        <div className="flex items-center gap-1.5 shrink-0">
          <Button
            size="sm"
            variant={mode === "render" ? "secondary" : "ghost"}
            aria-pressed={mode === "render"}
            onClick={() => setMode("render")}
          >
            <Eye className="h-3 w-3" /> SVG
          </Button>
          <Button
            size="sm"
            variant={mode === "source" ? "secondary" : "ghost"}
            aria-pressed={mode === "source"}
            onClick={() => setMode("source")}
          >
            <Code2 className="h-3 w-3" /> Source
          </Button>
          <Button
            size="sm"
            variant="ghost"
            aria-label="Copy Mermaid diagram source"
            onClick={() => {
              navigator.clipboard?.writeText(code);
              pushToast("Diagram Mermaid source copied", "info");
            }}
          >
            <Copy className="h-3 w-3" />
          </Button>
        </div>
      </div>

      {mode === "source" ? (
        <pre className="overflow-x-auto p-4 font-mono text-xs leading-relaxed text-[#cbd5e1]">
          {code}
        </pre>
      ) : error ? (
        <div role="alert" className="p-4 text-xs text-[#fca5a5]">
          Could not render diagram: {error}
        </div>
      ) : svg ? (
        <div
          role="img"
          aria-label={title}
          className="overflow-x-auto p-4 flex justify-center [&_svg]:max-w-full [&_svg]:h-auto"
          dangerouslySetInnerHTML={{ __html: svg }}
        />
      ) : (
        <div role="status" className="p-8 text-center text-xs text-[#64748b]">
          Rendering diagram...
        </div>
      )}
    </div>
  );
}
