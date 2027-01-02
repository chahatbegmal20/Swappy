"use client";

import { createContext, useContext } from "react";
import type { Playback } from "./playback";
import type { Levels } from "./stage";
import type { Selection } from "./timeline";
import type { Capabilities, CreateRequest, Scene, StudioState, Timeline } from "./types";
import type { StudioApi } from "./use-studio";

export type ToolId = "media" | "create" | "clips" | "audio" | "text" | "captions" | "transitions" | "effects" | "templates" | "analysis";
export type SideId = "help" | "properties" | "insights" | "history";
export type DialogId = "export" | "publish" | "generate" | "models" | "details" | "save" | null;

export interface Editor {
  id: string;
  state: StudioState;
  api: StudioApi;
  caps?: Capabilities;
  timeline?: Timeline;
  play: Playback;
  levels: Levels;
  savedLevels: Levels;
  setLevel: (k: keyof Levels, v: number) => void;
  commitLevel: (k: keyof Levels, v: number) => void;
  selection: Selection;
  select: (s: Selection) => void;
  scene?: Scene;
  openTool: (t: ToolId) => void;
  openSide: (s: SideId) => void;
  openDialog: (d: DialogId) => void;
  createSeed: Partial<CreateRequest> | null;
  startCreate: (seed: Partial<CreateRequest>) => void;
  jump: (t: number) => void;
}

const Ctx = createContext<Editor | null>(null);
export const EditorProvider = Ctx.Provider;
export function useEditor() {
  const e = useContext(Ctx);
  if (!e) throw new Error("Editor missing");
  return e;
}
