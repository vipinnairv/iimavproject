import { BarChart, HeatmapChart, LineChart, TreemapChart } from "echarts/charts";
import { AriaComponent, GridComponent, LegendComponent, MarkLineComponent, TooltipComponent, VisualMapComponent } from "echarts/components";
import { init, use, type ECharts } from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { useEffect, useRef, useSyncExternalStore } from "react";

use([BarChart, HeatmapChart, LineChart, TreemapChart, AriaComponent, GridComponent, LegendComponent, MarkLineComponent, TooltipComponent, VisualMapComponent, CanvasRenderer]);

// Fixed order, checked for colour blind readers in both modes. A colour belongs to a name and never to a rank.
const LIGHT = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];
const DARK = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"];
export const CATEGORIES = ["Startup Support", "Manpower", "Overhead", "Experts and Consultants", "Impact Measurement and Research", "Travel",
  "Events and Programmes", "IT and Infrastructure", "Marketing and Content"];

const watch = new Set<() => void>();
const stored = () => { try { return localStorage.getItem("bva-mode"); } catch { return null; } };
let dark = stored() === "dark";
const show = () => { document.documentElement.dataset.theme = dark ? "dark" : "light"; };
show();
export const flip = () => {
  dark = !dark;
  try { localStorage.setItem("bva-mode", dark ? "dark" : "light"); } catch { /* private window */ }
  show();
  watch.forEach((f) => f());
};
/** Dark or white words on a filled box, whichever reads better. */
const on = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  const y = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  return 1.05 / (y + 0.05) > (y + 0.05) / 0.056 ? "#ffffff" : "#0b1220";
};
export function useLook() {
  const d = useSyncExternalStore((f) => { watch.add(f); return () => watch.delete(f); }, () => dark);
  const hue = d ? DARK : LIGHT;
  const grey = d ? "#7d879c" : "#8791a5";
  return { dark: d, hue, grey, ink: d ? "#eef2fb" : "#0f172a", soft: d ? "#a3adc2" : "#5b6474", line: d ? "#2b3650" : "#e3e9f4", card: d ? "#141b2d" : "#ffffff",
    track: d ? "#33405e" : "#d5def0", ramp: d ? ["#1b2540", "#1757ac", "#338ced", "#9dc8f7"] : ["#eef5fe", "#9dc8f7", "#338ced", "#0f4a96"],
    category: (c: string | null) => hue[CATEGORIES.indexOf(c ?? "")] ?? grey, on, entity: (e: string) => (e === "FCRA" ? hue[0] : hue[1]) };
}
export type Look = ReturnType<typeof useLook>;

export const esc = (s: unknown) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
/** Tooltip: the value is strong, the name comes after it. All names are escaped. */
export const tip = (title: string, rows: [string | null, string, string][], foot = "") =>
  `<div class="tip"><b>${esc(title)}</b>${rows.map(([c, v, n]) =>
    `<div><i style="background:${c ?? "transparent"}"></i><strong>${esc(v)}</strong><span>${esc(n)}</span></div>`).join("")}${foot ? `<em>${esc(foot)}</em>` : ""}</div>`;

export function Chart({ option, height, label, onPick, columns }: { option: object; height: number; label: string; onPick?: (p: any) => void; columns?: number }) {
  const box = useRef<HTMLDivElement>(null), chart = useRef<ECharts | null>(null), pick = useRef(onPick);
  const look = useLook();
  pick.current = onPick;
  useEffect(() => {
    const c = (chart.current = init(box.current!));
    if (!columns) c.on("click", (p) => pick.current?.(p));
    // With columns, a click anywhere in a month counts, so a short bar is as easy to hit as a tall one.
    else c.getZr().on("click", (e) => {
      const at = [e.offsetX, e.offsetY], n = c.containPixel("grid", at) ? Math.round(c.convertFromPixel("grid", at)[0]) : -1;
      if (n >= 0 && n < columns) pick.current?.({ dataIndex: n });
    });
    const o = new ResizeObserver(() => c.resize());
    o.observe(box.current!);
    return () => { o.disconnect(); c.dispose(); };
  }, [columns]);
  useEffect(() => {
    chart.current!.setOption({
      aria: { enabled: true, label: { description: label } }, textStyle: { fontFamily: getComputedStyle(document.body).fontFamily, color: look.ink },
      animationDuration: 700, animationDurationUpdate: 450,
      ...option,
      tooltip: { backgroundColor: look.card, borderColor: look.line, textStyle: { color: look.ink, fontSize: 13 }, confine: true,
        extraCssText: "box-shadow:0 12px 32px rgba(8,39,88,.18);border-radius:12px;", ...(option as any).tooltip },
    }, { notMerge: true });
  }, [option, look.dark, columns]);
  return <div ref={box} style={{ height, cursor: onPick ? "pointer" : "default" }} role="img" aria-label={label} />;
}
export const axis = (l: Look, more: object = {}) => ({ axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: l.soft, fontSize: 12 },
  splitLine: { lineStyle: { color: l.line } }, ...more });
export const legend = (l: Look, data?: string[]) => ({ top: 0, left: 0, itemWidth: 12, itemHeight: 12, itemGap: 16, icon: "roundRect", type: "scroll", data,
  textStyle: { color: l.soft, fontSize: 12 }, pageIconColor: l.ink, pageTextStyle: { color: l.soft } });
