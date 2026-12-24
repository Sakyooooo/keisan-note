import { useCallback, useEffect, useState } from "react";
import { api } from "./api";

/** 自分で付ける名前と目印。索引 DB の notes 表（target = "label"）に入れる。読み込むフォルダには書かない */
export type Label = { name?: string; mark?: string };
export type Labels = Record<string, Label>;

/** 目印の色（名前は画面に出す） */
export const MARKS: { id: string; label: string; color: string }[] = [
  { id: "red", label: "赤", color: "#d64545" },
  { id: "orange", label: "橙", color: "#e08a1e" },
  { id: "yellow", label: "黄", color: "#d9b310" },
  { id: "green", label: "緑", color: "#3a9a4f" },
  { id: "blue", label: "青", color: "#3a74c9" },
  { id: "purple", label: "紫", color: "#8a55c2" },
  { id: "gray", label: "灰", color: "#8b8f94" },
];
export const markOf = (id?: string) => MARKS.find((m) => m.id === id);

/** 名前を付ける対象の id。フォルダ・名前の頭（小見出し）・分子（フォルダとグループ名） */
export const labelId = {
  dir: (dir: string) => `dir:${dir}`,
  sec: (dir: string, prefix: string) => `sec:${dir}|${prefix}`,
  group: (dir: string, name: string) => `group:${dir}|${name}`,
};

const parse = (text: string): Label | null => {
  try {
    const v = JSON.parse(text);
    if (!v || typeof v !== "object") return null;
    const name = typeof v.name === "string" ? v.name.trim() : "";
    const mark = typeof v.mark === "string" && markOf(v.mark) ? v.mark : "";
    return name || mark ? { ...(name ? { name } : {}), ...(mark ? { mark } : {}) } : null;
  } catch {
    return null;
  }
};

export function useLabels() {
  const [labels, setLabels] = useState<Labels>({});
  useEffect(() => {
    api.notes("label").then((ns) => {
      const m: Labels = {};
      for (const n of ns) {
        const l = parse(n.text);
        if (l) m[n.target_id] = l;
      }
      setLabels(m);
    }).catch(() => {});
  }, []);
  const save = useCallback(async (id: string, l: Label) => {
    const name = (l.name || "").trim();
    const mark = l.mark && markOf(l.mark) ? l.mark : "";
    setLabels((cur) => {
      const next = { ...cur };
      if (name || mark) next[id] = { ...(name ? { name } : {}), ...(mark ? { mark } : {}) };
      else delete next[id];
      return next;
    });
    try {
      await api.saveNote("label", id, name || mark ? JSON.stringify({ name, mark }) : "");
    } catch (e) {
      alert("名前・目印を保存できませんでした：" + String((e as Error)?.message || e));
    }
  }, []);
  return { labels, save };
}
